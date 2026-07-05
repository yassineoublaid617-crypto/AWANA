from fastapi import FastAPI, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
import json
import os
import shutil
from datetime import datetime

app = FastAPI()

templates = Jinja2Templates(directory=".")

UPLOAD_DIR = "static/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

DB_FILE = "database.json"

def read_db():
    if not os.path.exists(DB_FILE):
        return {"products": [], "users": [], "merchants": [], "orders": []}
    with open(DB_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
        if "merchants" not in data: data["merchants"] = []
        if "orders" not in data: data["orders"] = []
        return data

def write_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

@app.get("/", response_class=HTMLResponse)
async def landing_page(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

@app.get("/marketplace", response_class=HTMLResponse)
async def marketplace_page(request: Request, user_type: str = "customer", phone: str = ""):
    db = read_db()
    
    # فلترة المنتجات والطلبات على حسب شكون داخل
    if user_type == "merchant" and phone:
        products = [p for p in db["products"] if p["merchant_id"] == phone]
        orders = [o for o in db["orders"] if o["merchant_id"] == phone]
    else:
        products = db["products"]
        orders = [o for o in db["orders"] if o["customer_phone"] == phone]
    
    user_points = 0
    user_history = []
    
    if user_type == "customer" and phone:
        user_found = False
        for u in db["users"]:
            if u.get("phone") == phone:
                user_points = u.get("points", 0)
                user_history = u.get("history", [])
                user_found = True
                break
        if not user_found:
            new_user = {
                "phone": phone,
                "user_type": "customer",
                "password": "123",
                "points": 10,
                "history": [{"description": "هدية ترحيبية عند التسجيل", "points": 10}]
            }
            db["users"].append(new_user)
            write_db(db)
            user_points = 10
            user_history = new_user["history"]

    return templates.TemplateResponse(request=request, name="marketplace.html", context={
        "products": products,
        "orders": orders,
        "user_type": user_type,
        "phone": phone,
        "user_points": user_points,
        "user_history": user_history
    })

@app.post("/login")
async def login(user_type: str = Form(...), phone: str = Form(...), password: str = Form(None)):
    db = read_db()
    if user_type == "merchant":
        merchant_found = None
        for m in db["merchants"]:
            if m["phone_number"] == phone:
                merchant_found = m
                break
        if merchant_found:
            if merchant_found["password"] != password:
                return HTMLResponse("<h3 style='text-align:center; color:red; margin-top:50px;'>خطأ في كلمة السر!</h3>", status_code=400)
        else:
            if not password:
                return HTMLResponse("<h3 style='text-align:center; color:red; margin-top:50px;'>يرجى إدخال كلمة سر للحساب الجديد!</h3>", status_code=400)
            db["merchants"].append({"phone_number": phone, "password": password, "created_at": datetime.now().strftime("%Y-%m-%d %H:%M")})
            write_db(db)
    return RedirectResponse(url=f"/marketplace?user_type={user_type}&phone={phone}", status_code=303)

@app.post("/add-product")
async def add_product(
    merchant_id: str = Form(...), store_name: str = Form(...), product_name: str = Form(...),
    price: float = Form(...), whatsapp_number: str = Form(...), description: str = Form(""),
    image_file: UploadFile = File(None)
):
    image_url = ""
    if image_file and image_file.filename:
        file_extension = os.path.splitext(image_file.filename)[1]
        filename = f"{merchant_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}{file_extension}"
        file_path = os.path.join(UPLOAD_DIR, filename)
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(image_file.file, buffer)
        image_url = f"/static/uploads/{filename}"

    db = read_db()
    new_product = {
        "id": len(db["products"]) + 1, "merchant_id": merchant_id, "store_name": store_name,
        "product_name": product_name, "price": price, "image_url": image_url,
        "whatsapp_number": whatsapp_number, "description": description, "created_at": datetime.now().strftime("%Y-%m-%d %H:%M")
    }
    db["products"].insert(0, new_product)
    write_db(db)
    return RedirectResponse(url=f"/marketplace?user_type=merchant&phone={merchant_id}", status_code=303)

# 🛒 نظام الطلبات المباشرة الجديد وسط السيت
@app.post("/create-order")
async def create_order(product_id: int = Form(...), customer_phone: str = Form(...)):
    db = read_db()
    product = next((p for p in db["products"] if p["id"] == product_id), None)
    if not product or not customer_phone:
        return {"status": "error", "message": "المنتج أو الهاتف غير صالح"}
    
    new_order = {
        "order_id": len(db["orders"]) + 1,
        "product_id": product["id"],
        "product_name": product["product_name"],
        "price": product["price"],
        "merchant_id": product["merchant_id"],
        "store_name": product["store_name"],
        "customer_phone": customer_phone,
        "status": "قيد الانتظار",
        "date": datetime.now().strftime("%Y-%m-%d %H:%M")
    }
    db["orders"].insert(0, new_order)
    write_db(db)
    return RedirectResponse(url=f"/marketplace?user_type=customer&phone={customer_phone}", status_code=303)

# ✅ موافقة التاجر على الطلب وإرسال النقط أوتوماتيكياً للزبون
@app.post("/complete-order")
async def complete_order(order_id: int = Form(...), merchant_id: str = Form(...)):
    db = read_db()
    order = next((o for o in db["orders"] if o["order_id"] == order_id and o["merchant_id"] == merchant_id), None)
    
    if order and order["status"] == "قيد الانتظار":
        order["status"] = "مكتمل"
        # احتساب النقط (نقطة واحدة على كل 10 دراهم)
        earned_points = max(1, int(order["price"] / 10))
        
        # إضافة النقاط لحساب الزبون الموحد وتحديث السجل
        for c in db["users"]:
            if c.get("phone") == order["customer_phone"]:
                c["points"] += earned_points
                if "history" not in c: c["history"] = []
                c["history"].insert(0, {
                    "description": f"شراء {order['product_name']} من {order['store_name']}", 
                    "points": earned_points
                })
                break
        write_db(db)
        
    return RedirectResponse(url=f"/marketplace?user_type=merchant&phone={merchant_id}", status_code=303)

@app.post("/delete-product")
async def delete_product(product_id: int = Form(...), merchant_id: str = Form(...)):
    db = read_db()
    db["products"] = [p for p in db["products"] if not (p["id"] == product_id and p["merchant_id"] == merchant_id)]
    write_db(db)
    return RedirectResponse(url=f"/marketplace?user_type=merchant&phone={merchant_id}", status_code=303)