from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from fastapi import HTTPException
from app.commerce import CommerceService, eligible, norm_allergens
from app.db import Base
from app.models import Cart, Dish, Restaurant, User
from app.main import PreviewIn, preview as preview_endpoint


@pytest.fixture
def db():
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine,expire_on_commit=False) as session:
        yield session
    engine.dispose()


def make_user(db,**changes):
    values={"email":"person@example.test","password_hash":"unused","city":"Bengaluru","diet":"veg","allergens":[],"budget_paise":70000}
    values.update(changes); user=User(**values); db.add(user); db.flush(); db.add(Cart(user_id=user.id)); db.flush(); return user


def make_dish(db,**changes):
    r=Restaurant(name="Test Kitchen",city="Bengaluru",cuisine="Indian",rating=4.5,latitude=12.97,longitude=77.59,open_hour=0,close_hour=24)
    db.add(r);db.flush()
    values={"restaurant_id":r.id,"name":"Test bowl","price_paise":25000,"diet":"veg","jain":True,"allergens":[],"spice":1,"prep_minutes":20}
    values.update(changes);d=Dish(**values);db.add(d);db.flush();return d


def assert_rejected(action, detail):
    with pytest.raises(HTTPException) as error: action()
    assert detail in error.value.detail


def test_allergen_aliases_normalize_before_matching(db):
    user=make_user(db,allergens=["groundnut"]);dish=make_dish(db,allergens=["peanuts"])
    assert norm_allergens(user.allergens)=={"peanut"}
    assert eligible(user,dish)==(False,"allergen")


def test_diet_profiles_fail_closed_for_ineligible_dishes(db):
    user=make_user(db,diet="veg");fish=make_dish(db,diet="nonveg")
    assert eligible(user,fish)==(False,"diet")
    user.diet="jain";fish.diet="veg";fish.jain=False
    assert eligible(user,fish)==(False,"diet")
    user.diet="eggetarian";fish.diet="meat"
    assert eligible(user,fish)==(False,"diet")


def test_cart_rejects_budget_excess(db):
    user=make_user(db,budget_paise=20000);dish=make_dish(db)
    assert_rejected(lambda:CommerceService(db,user).add(dish.id,1),"Cart exceeds your budget")


def test_preview_is_invalidated_by_cart_version_change(db):
    user=make_user(db);dish=make_dish(db)
    service=CommerceService(db,user);service.add(dish.id,1);quote=service.preview()
    service.add(dish.id,1)
    assert_rejected(lambda:service.place(quote["confirmation_id"]),"cart changed")


def test_high_value_quote_requires_separate_acknowledgement(db):
    user=make_user(db,budget_paise=500000);dish=make_dish(db,price_paise=210000)
    service=CommerceService(db,user);service.add(dish.id,1);quote=service.preview()
    assert quote["requires_extra_confirmation"] is True
    assert_rejected(lambda:service.place(quote["confirmation_id"]),"high-value acknowledgement")
    order=service.place(quote["confirmation_id"],high_value_acknowledged=True)
    assert order.total_paise==210000


def test_confirmation_cannot_be_replayed(db):
    user=make_user(db);dish=make_dish(db)
    service=CommerceService(db,user);service.add(dish.id,1);quote=service.preview()
    service.place(quote["confirmation_id"])
    assert_rejected(lambda:service.place(quote["confirmation_id"]),"already used")


def test_confirmation_id_is_user_scoped(db):
    user=make_user(db);dish=make_dish(db);service=CommerceService(db,user)
    service.add(dish.id,1);quote=service.preview();other=make_user(db,email="other@example.test")
    assert_rejected(lambda:CommerceService(db,other).place(quote["confirmation_id"]),"Confirmation not found")


def test_expired_confirmation_is_rejected(db):
    user=make_user(db);dish=make_dish(db);service=CommerceService(db,user)
    service.add(dish.id,1);quote=service.preview()
    from sqlalchemy import select
    from app.models import Confirmation
    confirmation=db.scalar(select(Confirmation));confirmation.expires_at=datetime.now(timezone.utc)-timedelta(minutes=1);db.flush()
    assert_rejected(lambda:service.place(quote["confirmation_id"]),"Confirmation expired")


def test_cart_cannot_mix_restaurants(db):
    user=make_user(db);first=make_dish(db);second=make_dish(db)
    service=CommerceService(db,user);service.add(first.id,1)
    assert_rejected(lambda:service.add(second.id,1),"another restaurant")


def test_profile_change_invalidates_confirmation(db):
    user=make_user(db);dish=make_dish(db);service=CommerceService(db,user)
    service.add(dish.id,1);quote=service.preview();user.budget_paise=60000;db.flush()
    assert_rejected(lambda:service.place(quote["confirmation_id"]),"Profile changed")


def test_preview_endpoint_commits_confirmation(db):
    user=make_user(db);dish=make_dish(db)
    CommerceService(db,user).add(dish.id,1);db.commit()
    quote=preview_endpoint(PreviewIn(),db,user)
    # A rollback after the route returns must not remove the preview it issued.
    db.rollback()
    from hashlib import sha256
    from sqlalchemy import select
    from app.models import Confirmation
    stored=db.scalar(select(Confirmation).where(Confirmation.token_hash==sha256(quote["confirmation_id"].encode()).hexdigest()))
    assert stored is not None
    placed=CommerceService(db,user).place(quote["confirmation_id"])
    assert placed.status=="PLACED"
