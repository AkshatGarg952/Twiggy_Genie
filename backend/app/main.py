from contextlib import asynccontextmanager
from pathlib import Path
import json
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.auth import current_user, hash_password, issue_token, verify_password
from app.config import settings
from app.db import Base, engine, get_db
from app.models import Cart, Dish, Order, Restaurant, User
from app.commerce import CommerceService, cart_view, eligible, open_now


class AuthIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class EvalIn(BaseModel):
    diet: str = "veg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: float = 700

class ProfilePatch(BaseModel):
    city: str | None = None
    address: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    budget: float | None = None

class AddIn(BaseModel):
    dish_id: int
    quantity: int = Field(ge=1, le=50)
    operation: str = "add"

class PreviewIn(BaseModel):
    notes: str | None = None

class PlaceIn(BaseModel):
    confirmation_id: str
    high_value_acknowledged: bool = False

class ChatIn(BaseModel):
    message: str
    history: list[dict] = []


def seed_catalog(db: Session):
    if db.scalar(select(Restaurant.id).limit(1)): return
    path=Path(__file__).parent / "data" / "sample_catalog.json"
    data=json.loads(path.read_text(encoding="utf-8"))
    for row in data["restaurants"]:
        r=Restaurant(name=row["name"],city=row["city"],cuisine=row["cuisine"],rating=row["rating"])
        db.add(r); db.flush()
        for d in row["dishes"]: db.add(Dish(restaurant_id=r.id,**d))
    db.commit()


@asynccontextmanager
async def lifespan(app):
    if settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(engine)
    if settings.seed_demo_catalog:
        with Session(engine) as db: seed_catalog(db)
    if "mcp" in globals():
        async with mcp.session_manager.run():
            yield
    else:
        yield

app=FastAPI(title="Twiggy Genie API",version="0.1.0",lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=[settings.frontend_origin],allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
_eval_attempts: dict[str,list[float]]={}

@app.middleware("http")
async def authenticate_mcp_requests(request: Request, call_next):
    if request.url.path=="/mcp" or request.url.path.startswith("/mcp/"):
        import jwt
        auth=request.headers.get("authorization","")
        if not auth.lower().startswith("bearer "):
            return JSONResponse({"error":"unauthorized","message":"Bearer token required"},status_code=401)
        try:
            payload=jwt.decode(auth[7:],settings.jwt_secret,algorithms=["HS256"])
            user_id=int(payload["sub"])
            with Session(engine) as db:
                if not db.get(User,user_id): raise ValueError("unknown user")
        except Exception:
            return JSONResponse({"error":"unauthorized","message":"Invalid or expired token"},status_code=401)
    return await call_next(request)


@app.get("/health")
def health(): return {"status":"ok"}

@app.post("/api/auth/signup")
def signup(body: AuthIn, db: Session=Depends(get_db)):
    if db.scalar(select(User).where(User.email==body.email.lower())): raise HTTPException(409,"Email already registered")
    user=User(email=body.email.lower(),password_hash=hash_password(body.password)); db.add(user); db.flush(); db.add(Cart(user_id=user.id)); db.commit()
    return {"token":issue_token(user),"user_id":user.id}

@app.post("/api/auth/login")
def login(body: AuthIn, db: Session=Depends(get_db)):
    user=db.scalar(select(User).where(User.email==body.email.lower()))
    if not user or not verify_password(body.password,user.password_hash): raise HTTPException(401,"Invalid email or password")
    return {"token":issue_token(user),"user_id":user.id}

@app.post("/api/eval/token")
def eval_token(body: EvalIn, request: Request, db: Session=Depends(get_db)):
    import time
    key=request.client.host if request.client else "unknown"
    recent=[stamp for stamp in _eval_attempts.get(key,[]) if time.time()-stamp<60]
    if len(recent)>=15: raise HTTPException(429,"Too many evaluation tokens requested; retry shortly")
    recent.append(time.time());_eval_attempts[key]=recent
    if body.diet not in {"veg","jain","eggetarian","nonveg"} or body.budget <= 0: raise HTTPException(422,"Invalid diet or budget")
    email=f"eval-{__import__('secrets').token_hex(12)}@twiggy.local"
    user=User(email=email,password_hash=hash_password(__import__('secrets').token_urlsafe(24)),city=body.city,diet=body.diet,allergens=body.allergens,budget_paise=int(body.budget*100)); db.add(user); db.flush(); db.add(Cart(user_id=user.id)); db.commit()
    return {"token":issue_token(user)}

@app.get("/api/profile")
def profile(user: User=Depends(current_user)):
    return {"email":user.email,"city":user.city,"address":user.address,"diet":user.diet,"allergens":user.allergens,"budget":user.budget_paise/100}

@app.patch("/api/profile")
def patch_profile(body: ProfilePatch, db: Session=Depends(get_db), user: User=Depends(current_user)):
    values=body.model_dump(exclude_unset=True)
    for key,value in values.items():
        if key=="budget":
            if value<=0: raise HTTPException(422,"Budget must be positive")
            user.budget_paise=int(value*100)
        else: setattr(user,key,value)
    db.commit(); return profile(user)

@app.get("/api/restaurants")
def restaurants(city: str|None=None,cuisine: str|None=None,max_price: float|None=None,min_rating: float|None=None,spice: int|None=None,db: Session=Depends(get_db),user: User=Depends(current_user)):
    return CommerceService(db,user).search(city,cuisine,max_price,min_rating,spice)

@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: int,db: Session=Depends(get_db),user: User=Depends(current_user)):
    r=db.get(Restaurant,restaurant_id)
    if not r: raise HTTPException(404,"Restaurant not found")
    return {"restaurant":{"id":r.id,"name":r.name,"city":r.city,"cuisine":r.cuisine,"rating":r.rating,"open":open_now(r)},"dishes":[{"id":d.id,"name":d.name,"description":d.description,"price_paise":d.price_paise,"diet":d.diet,"jain":d.jain,"allergens":d.allergens,"spice":d.spice,"prep_minutes":d.prep_minutes} for d in r.dishes if eligible(user,d)[0]]}

@app.get("/api/cart")
def view_cart(db: Session=Depends(get_db),user: User=Depends(current_user)): return cart_view(db,user)

@app.put("/api/cart/items/{dish_id}")
def update_cart(dish_id: int,body: AddIn,db: Session=Depends(get_db),user: User=Depends(current_user)):
    if body.dish_id != dish_id: raise HTTPException(422,"dish id mismatch")
    result=CommerceService(db,user).add(dish_id,body.quantity,body.operation)
    db.commit()
    return result

@app.delete("/api/cart/items/{dish_id}")
def remove_cart(dish_id: int,db: Session=Depends(get_db),user: User=Depends(current_user)):
    result=CommerceService(db,user).add(dish_id,0,"remove")
    db.commit()
    return result

@app.post("/api/orders/preview")
def preview(body: PreviewIn,db: Session=Depends(get_db),user: User=Depends(current_user)):
    quote=CommerceService(db,user).preview()
    db.commit()
    return quote

@app.post("/api/orders")
def place(body: PlaceIn,db: Session=Depends(get_db),user: User=Depends(current_user)):
    try:
        order=CommerceService(db,user).place(body.confirmation_id,body.high_value_acknowledged); db.commit()
    except Exception:
        db.rollback(); raise
    return {"order_id":order.id,"status":order.status,"total_paise":order.total_paise}

@app.get("/api/orders")
def orders(db: Session=Depends(get_db),user: User=Depends(current_user)):
    return [CommerceService(db,user).track(o) for o in db.scalars(select(Order).where(Order.user_id==user.id).order_by(Order.id.desc())).all()]

@app.get("/api/orders/{order_id}")
def track_order(order_id:int,db: Session=Depends(get_db),user: User=Depends(current_user)):
    order=db.scalar(select(Order).where(Order.id==order_id,Order.user_id==user.id))
    if not order: raise HTTPException(404,"Order not found")
    result=CommerceService(db,user).track(order); db.commit(); return result

@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id:int,db: Session=Depends(get_db),user: User=Depends(current_user)):
    order=db.scalar(select(Order).where(Order.id==order_id,Order.user_id==user.id))
    if not order: raise HTTPException(404,"Order not found")
    if order.status not in {"PLACED","ACCEPTED"}: raise HTTPException(409,"Order can no longer be cancelled")
    order.status="CANCELLED"; order.status_history.append({"status":"CANCELLED","at":__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat()}); db.commit()
    return {"order_id":order.id,"status":order.status}

@app.post("/api/chat/stream")
async def chat(body: ChatIn,user: User=Depends(current_user)):
    from fastapi import Request
    # Keep a usable local experience without model credentials; configured sessions use Gemini + remote MCP.
    user_token=issue_token(user)
    async def events():
        if settings.google_api_key:
            try:
                from app.agent import stream_agent
                async for name,data in stream_agent(user_token,body.history,body.message):
                    if name=="text_delta": data={"text":data}
                    yield f"event: {name}\ndata: {json.dumps(data)}\n\n"
                yield "event: done\ndata: {}\n\n"
                return
            except Exception as exc:
                yield f"event: error\ndata: {json.dumps({'message':'The assistant is temporarily unavailable.'})}\n\n"
                yield "event: done\ndata: {}\n\n"
                return
        message="I can help you find a meal. Browse restaurants, add eligible dishes to your cart, then ask me to preview the order. I will wait for your explicit confirmation before placing it."
        yield f"event: text_delta\ndata: {json.dumps({'text':message})}\n\n"
        yield "event: done\ndata: {}\n\n"
    from fastapi.responses import StreamingResponse
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache"})


# MCP is mounted with the official SDK below. The request Authorization header is the only source of identity.
try:
    from mcp.server.fastmcp import FastMCP, Context
    from mcp.server.transport_security import TransportSecuritySettings
    allowed_hosts=[x.strip() for x in settings.mcp_allowed_hosts.split(",") if x.strip()]
    mcp=FastMCP("Twiggy Genie",stateless_http=True,streamable_http_path="/",transport_security=TransportSecuritySettings(allowed_hosts=allowed_hosts))

    def mcp_identity(ctx: Context, db: Session):
        request=ctx.request_context.request
        auth=request.headers.get("authorization","")
        if not auth.lower().startswith("bearer "): raise ValueError("Bearer token required")
        import jwt
        try: uid=int(jwt.decode(auth[7:],settings.jwt_secret,algorithms=["HS256"])["sub"])
        except Exception: raise ValueError("Invalid or expired token")
        u=db.get(User,uid)
        if not u: raise ValueError("Invalid or expired token")
        return u

    @mcp.tool()
    def search_restaurants(ctx: Context,cuisine: str|None=None,max_price: float|None=None,min_rating: float|None=None,spice: int|None=None,city: str|None=None):
        """Search open restaurants with dishes eligible for the authenticated user."""
        with Session(engine) as db: return CommerceService(db,mcp_identity(ctx,db)).search(city,cuisine,max_price,min_rating,spice)

    @mcp.tool()
    def get_menu(ctx: Context,restaurant_id: int):
        """Read a restaurant menu and eligibility for the authenticated profile."""
        with Session(engine) as db:
            user=mcp_identity(ctx,db); r=db.get(Restaurant,restaurant_id)
            if not r: return {"error":"not_found"}
            return {"restaurant":r.name,"dishes":[{"id":d.id,"name":d.name,"price_paise":d.price_paise,"diet":d.diet,"allergens":d.allergens} for d in r.dishes if eligible(user,d)[0]]}

    @mcp.tool()
    def add_to_cart(ctx: Context,dish_id: int,quantity: int,operation: str="add"):
        """Add, set or remove a dish quantity. Cart policy is rechecked server-side."""
        with Session(engine) as db:
            user=mcp_identity(ctx,db); result=CommerceService(db,user).add(dish_id,quantity,operation); db.commit(); return result

    @mcp.tool()
    def view_cart(ctx: Context):
        """View the authenticated user's active cart."""
        with Session(engine) as db: return cart_view(db,mcp_identity(ctx,db))

    @mcp.tool()
    def preview_order(ctx: Context,notes: str=""):
        """Create an expiring quote bound to the current cart version."""
        with Session(engine) as db:
            result=CommerceService(db,mcp_identity(ctx,db)).preview(); db.commit(); return result

    @mcp.tool()
    def place_order(ctx: Context,confirmation_id: str,high_value_acknowledged: bool=False):
        """Place exactly the quoted order. External clients must first obtain user consent."""
        with Session(engine) as db:
            order=CommerceService(db,mcp_identity(ctx,db)).place(confirmation_id,high_value_acknowledged); db.commit(); return {"order_id":order.id,"status":order.status,"total_paise":order.total_paise}

    @mcp.tool()
    def track_order(ctx: Context,order_id: int):
        """Read lifecycle status for an order owned by the authenticated user."""
        with Session(engine) as db:
            user=mcp_identity(ctx,db); order=db.scalar(select(Order).where(Order.id==order_id,Order.user_id==user.id))
            return {"error":"not_found"} if not order else CommerceService(db,user).track(order)

    @mcp.tool()
    def cancel_order(ctx: Context,order_id: int):
        """Cancel an owned order before preparation starts."""
        with Session(engine) as db:
            user=mcp_identity(ctx,db); order=db.scalar(select(Order).where(Order.id==order_id,Order.user_id==user.id))
            if not order: return {"error":"not_found"}
            if order.status not in {"PLACED","ACCEPTED"}: return {"error":"too_late","status":order.status}
            order.status="CANCELLED"; db.commit(); return {"order_id":order.id,"status":order.status}

    app.mount("/mcp",mcp.streamable_http_app())
except ImportError:
    @app.get("/mcp")
    def mcp_unavailable(): raise HTTPException(503,"Install backend requirements to enable MCP")
