from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json, math, secrets
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.models import Cart, CartItem, Confirmation, Dish, Order, Restaurant, User

ALIASES = {"peanuts": "peanut", "groundnut": "peanut", "dairy": "milk", "milk products": "milk", "gluten": "wheat", "egg": "eggs"}
MEAT = {"nonveg", "non-veg", "meat", "chicken", "fish", "seafood", "mutton", "pork", "beef"}


def norm_allergens(values):
    return {ALIASES.get(str(v).strip().lower(), str(v).strip().lower()) for v in (values or [])}


def profile_fingerprint(user: User):
    state={"city":user.city,"address":user.address,"diet":user.diet,"allergens":sorted(norm_allergens(user.allergens)),"budget_paise":user.budget_paise}
    return sha256(json.dumps(state,sort_keys=True,separators=(",", ":")).encode()).hexdigest()


def eligible(user: User, dish: Dish):
    diet = user.diet.lower()
    kind = dish.diet.lower()
    if diet == "veg" and kind not in {"veg", "vegetarian"}: return False, "diet"
    if diet == "eggetarian" and kind in MEAT: return False, "diet"
    if diet == "jain" and not dish.jain: return False, "diet"
    if norm_allergens(user.allergens) & norm_allergens(dish.allergens): return False, "allergen"
    return True, None


def open_now(r: Restaurant):
    hour = datetime.now(timezone(timedelta(hours=5, minutes=30))).hour
    if r.open_hour == r.close_hour: return True
    if r.open_hour < r.close_hour: return r.open_hour <= hour < r.close_hour
    return hour >= r.open_hour or hour < r.close_hour


def get_cart(db: Session, user: User, create=True):
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if not cart and create:
        cart = Cart(user_id=user.id); db.add(cart); db.flush()
    return cart


def eta_minutes(items, restaurant: Restaurant):
    prep = max((d.prep_minutes for d, _ in items), default=0)
    # Documented estimate: 20 km/h over a short local route; Bengaluru fallback is restaurant coords.
    km = math.sqrt((restaurant.latitude - 12.9716) ** 2 + (restaurant.longitude - 77.5946) ** 2) * 111
    return prep + math.ceil(km / 20 * 60)


def cart_view(db: Session, user: User):
    cart = get_cart(db, user)
    items = []
    total = 0
    for ci in cart.items:
        d = db.get(Dish, ci.dish_id)
        if not d: continue
        items.append({"dish_id": d.id, "name": d.name, "quantity": ci.quantity, "unit_price_paise": d.price_paise, "line_total_paise": d.price_paise * ci.quantity, "allergens": d.allergens})
        total += d.price_paise * ci.quantity
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    return {"items": items, "restaurant_id": cart.restaurant_id, "restaurant": restaurant.name if restaurant else None, "total_paise": total, "eta_minutes": eta_minutes([(db.get(Dish, i["dish_id"]), i["quantity"]) for i in items], restaurant) if restaurant else 0, "version": cart.version, "budget_paise": user.budget_paise}


class CommerceService:
    def __init__(self, db: Session, user: User): self.db, self.user = db, user

    def search(self, city=None, cuisine=None, max_price=None, min_rating=None, spice=None):
        q = select(Restaurant).where(Restaurant.city.ilike(city or self.user.city))
        if cuisine: q = q.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
        result=[]
        for r in self.db.scalars(q).all():
            eligible_dishes=[]
            if not open_now(r): continue
            for d in r.dishes:
                ok,_=eligible(self.user,d)
                if ok and (max_price is None or d.price_paise <= int(max_price*100)) and (spice is None or d.spice <= spice):
                    eligible_dishes.append({"id":d.id,"name":d.name,"price_paise":d.price_paise,"diet":d.diet,"spice":d.spice,"prep_minutes":d.prep_minutes})
            if eligible_dishes and (min_rating is None or r.rating >= min_rating):
                result.append({"id":r.id,"name":r.name,"city":r.city,"cuisine":r.cuisine,"rating":r.rating,"dishes":eligible_dishes})
        return result

    def add(self, dish_id, quantity, operation="add"):
        if operation not in {"add","set","remove"}: raise HTTPException(422,"unsupported cart operation")
        if quantity < 0 or quantity > 50 or (operation != "remove" and quantity < 1): raise HTTPException(422,"quantity must be between 1 and 50")
        d=self.db.get(Dish,dish_id)
        if not d: raise HTTPException(404,"Dish not found")
        ok,reason=eligible(self.user,d)
        if not ok: raise HTTPException(409, f"Dish violates your {reason} restriction")
        r=d.restaurant
        if not open_now(r): raise HTTPException(409,"Restaurant is closed")
        c=get_cart(self.db,self.user)
        if c.restaurant_id and c.restaurant_id != r.id: raise HTTPException(409,"Cart has another restaurant; clear it before switching")
        c.restaurant_id=r.id
        ci=next((x for x in c.items if x.dish_id==d.id),None)
        if operation=="remove":
            if ci: c.items.remove(ci)
        elif ci:
            ci.quantity=quantity if operation=="set" else ci.quantity+quantity
        else: c.items.append(CartItem(dish_id=d.id,quantity=quantity))
        c.version += 1; self.db.flush()
        view=cart_view(self.db,self.user)
        if view["total_paise"] > self.user.budget_paise:
            self.db.rollback(); raise HTTPException(409,"Cart exceeds your budget")
        return view

    def preview(self):
        c=get_cart(self.db,self.user,False)
        if not c or not c.items: raise HTTPException(409,"Cart is empty")
        view=cart_view(self.db,self.user)
        if view["total_paise"] > self.user.budget_paise: raise HTTPException(409,"Cart exceeds your budget")
        if not open_now(self.db.get(Restaurant,c.restaurant_id)): raise HTTPException(409,"Restaurant is closed")
        raw=secrets.token_urlsafe(32); confirmation=Confirmation(token_hash=sha256(raw.encode()).hexdigest(),user_id=self.user.id,cart_version=c.version,profile_hash=profile_fingerprint(self.user),total_paise=view["total_paise"],expires_at=datetime.now(timezone.utc)+timedelta(minutes=10))
        self.db.add(confirmation); self.db.flush()
        return {**view,"confirmation_id":raw,"expires_at":confirmation.expires_at.isoformat(),"requires_extra_confirmation":view["total_paise"]>settings.high_value_limit_paise}

    def place(self, confirmation_id, high_value_acknowledged=False):
        c=get_cart(self.db,self.user,False)
        confirmation=self.db.scalar(select(Confirmation).where(Confirmation.token_hash==sha256(confirmation_id.encode()).hexdigest(),Confirmation.user_id==self.user.id).with_for_update())
        if not c or not confirmation: raise HTTPException(404,"Confirmation not found")
        if confirmation.consumed_at: raise HTTPException(409,"Confirmation already used")
        exp=confirmation.expires_at if confirmation.expires_at.tzinfo else confirmation.expires_at.replace(tzinfo=timezone.utc)
        if exp < datetime.now(timezone.utc) or c.version != confirmation.cart_version: raise HTTPException(409,"Confirmation expired or cart changed; preview again")
        if confirmation.profile_hash != profile_fingerprint(self.user): raise HTTPException(409,"Profile changed; preview again")
        view=cart_view(self.db,self.user)
        if view["total_paise"] != confirmation.total_paise or view["total_paise"]>self.user.budget_paise: raise HTTPException(409,"Quote changed or budget exceeded")
        if view["total_paise"]>settings.high_value_limit_paise and not high_value_acknowledged: raise HTTPException(409,"Explicit high-value acknowledgement required")
        r=self.db.get(Restaurant,c.restaurant_id)
        if not open_now(r): raise HTTPException(409,"Restaurant is closed")
        for i in view["items"]:
            d=self.db.get(Dish,i["dish_id"]); ok,_=eligible(self.user,d)
            if not ok: raise HTTPException(409,"Cart no longer meets profile restrictions")
        order=Order(user_id=self.user.id,total_paise=view["total_paise"],address_snapshot=self.user.address,items_snapshot=view["items"],status_history=[{"status":"PLACED","at":datetime.now(timezone.utc).isoformat()}],confirmation_id=confirmation.id)
        confirmation.consumed_at=datetime.now(timezone.utc); self.db.add(order)
        for ci in list(c.items): self.db.delete(ci)
        c.restaurant_id=None; c.version+=1; self.db.flush()
        return order

    def track(self, order):
        stages=[("PLACED",0),("ACCEPTED",5),("PREPARING",15),("OUT_FOR_DELIVERY",35),("DELIVERED",55)]
        age=(datetime.now(timezone.utc)-(order.created_at if order.created_at.tzinfo else order.created_at.replace(tzinfo=timezone.utc))).total_seconds()/60
        target=max(s for s,t in stages if age>=t)
        idx=[s for s,_ in stages].index(order.status); target_idx=[s for s,_ in stages].index(target)
        for status,_ in stages[idx+1:target_idx+1]: order.status=status; order.status_history.append({"status":status,"at":datetime.now(timezone.utc).isoformat()})
        return {"order_id":order.id,"status":order.status,"total_paise":order.total_paise,"timeline":order.status_history,"items":order.items_snapshot}

