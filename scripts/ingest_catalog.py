"""Validate and import a supplied catalog JSON or ZIP containing catalog.json.

Expected top level: {"restaurants": [{"name","city","cuisine","rating","dishes":[...]}]}.
Dish fields: name, price_paise, diet, jain, allergens, spice, prep_minutes.
"""
import argparse, json, zipfile, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"backend"))
from sqlalchemy import delete
from app.db import Base, SessionLocal, engine
from app.models import Dish, Restaurant

def read_input(path: Path):
    if path.suffix.lower()==".zip":
        with zipfile.ZipFile(path) as z:
            candidates=[n for n in z.namelist() if n.lower().endswith(".json") and ("catalog" in n.lower() or "restaurant" in n.lower())]
            if not candidates: raise ValueError("ZIP must contain catalog JSON; inspect its README/schema before adapting the importer")
            return json.loads(z.read(candidates[0]))
    return json.loads(path.read_text(encoding="utf-8"))

def main():
    p=argparse.ArgumentParser();p.add_argument("file");p.add_argument("--replace",action="store_true",help="replace current catalog after validation");a=p.parse_args(); data=read_input(Path(a.file))
    if not isinstance(data.get("restaurants"),list): raise ValueError("Expected restaurants array")
    for r in data["restaurants"]:
        for key in ("name","city","cuisine","rating","dishes"):
            if key not in r: raise ValueError(f"Restaurant is missing {key}")
        for d in r["dishes"]:
            for key in ("name","price_paise","diet","allergens","spice","prep_minutes"):
                if key not in d: raise ValueError(f"Dish {d.get('name','?')} is missing {key}")
            if int(d["price_paise"])<=0 or int(d["prep_minutes"])<=0: raise ValueError("Price and prep time must be positive")
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if a.replace:
            db.execute(delete(Dish));db.execute(delete(Restaurant))
        for row in data["restaurants"]:
            r=Restaurant(name=row["name"],city=row["city"],cuisine=row["cuisine"],rating=float(row["rating"]),latitude=float(row.get("latitude",12.9716)),longitude=float(row.get("longitude",77.5946)),open_hour=int(row.get("open_hour",0)),close_hour=int(row.get("close_hour",24)))
            db.add(r);db.flush()
            for d in row["dishes"]: db.add(Dish(restaurant_id=r.id,name=d["name"],description=d.get("description", ""),price_paise=int(d["price_paise"]),diet=d["diet"],jain=bool(d.get("jain",False)),allergens=d["allergens"],spice=int(d["spice"]),prep_minutes=int(d["prep_minutes"])))
        db.commit()
    print(f"Imported {len(data['restaurants'])} restaurants")
if __name__=="__main__":main()
