import os, sqlite3, secrets, json, io
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash, send_file
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-this-secret")
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(os.path.dirname(__file__), "smartserve.db"))

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con

def init_db():
    con=db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL,
      password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','kitchen','waiter'))
    );
    CREATE TABLE IF NOT EXISTS tables(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, token TEXT UNIQUE NOT NULL,
      seats INTEGER DEFAULT 4, active INTEGER DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS menu_items(
      id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, category TEXT NOT NULL,
      description TEXT DEFAULT '', price REAL NOT NULL, image TEXT DEFAULT '', available INTEGER DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS orders(
      id INTEGER PRIMARY KEY AUTOINCREMENT, table_id INTEGER NOT NULL,
      customer_name TEXT DEFAULT 'Guest', status TEXT DEFAULT 'Pending',
      total REAL NOT NULL, notes TEXT DEFAULT '', created_at TEXT NOT NULL,
      FOREIGN KEY(table_id) REFERENCES tables(id)
    );
    CREATE TABLE IF NOT EXISTS order_items(
      id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
      menu_item_id INTEGER, item_name TEXT NOT NULL, quantity INTEGER NOT NULL,
      unit_price REAL NOT NULL, notes TEXT DEFAULT '',
      FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS service_requests(
      id INTEGER PRIMARY KEY AUTOINCREMENT, table_id INTEGER NOT NULL,
      request_type TEXT NOT NULL, status TEXT DEFAULT 'Open', created_at TEXT NOT NULL,
      FOREIGN KEY(table_id) REFERENCES tables(id)
    );
    CREATE TABLE IF NOT EXISTS payments(
      id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
      amount REAL NOT NULL, method TEXT NOT NULL, status TEXT DEFAULT 'Demo paid',
      created_at TEXT NOT NULL, FOREIGN KEY(order_id) REFERENCES orders(id)
    );
    CREATE TABLE IF NOT EXISTS reviews(
      id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INTEGER NOT NULL,
      rating INTEGER NOT NULL, comment TEXT DEFAULT '', created_at TEXT NOT NULL,
      FOREIGN KEY(order_id) REFERENCES orders(id)
    );
    """)
    if con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
      con.executemany("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",[
        ("admin",generate_password_hash(os.environ.get("ADMIN_PASSWORD","Admin123!")),"admin"),
        ("kitchen",generate_password_hash("Kitchen123!"),"kitchen"),
        ("waiter",generate_password_hash("Waiter123!"),"waiter")])
    if con.execute("SELECT COUNT(*) FROM tables").fetchone()[0] == 0:
      con.executemany("INSERT INTO tables(name,token,seats) VALUES(?,?,?)",
        [(f"Table {i}",secrets.token_urlsafe(9),4) for i in range(1,7)])
    if con.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0] == 0:
      sample=[
       ("Cappuccino","Beverages","Espresso with steamed milk",90,"☕"),
       ("Cold Coffee","Beverages","Chilled coffee",110,"🧋"),
       ("Masala Tea","Beverages","Indian spiced tea",35,"🍵"),
       ("Veg Sandwich","Snacks","Fresh vegetable sandwich",80,"🥪"),
       ("Cheese Garlic Bread","Snacks","Toasted garlic bread",120,"🍞"),
       ("French Fries","Snacks","Crispy salted fries",90,"🍟"),
       ("Veg Burger","Mains","Classic vegetable burger",130,"🍔"),
       ("Margherita Pizza","Mains","Tomato, basil and cheese",180,"🍕"),
       ("Chocolate Brownie","Desserts","Warm chocolate brownie",95,"🍫")]
      con.executemany("INSERT INTO menu_items(name,category,description,price,image) VALUES(?,?,?,?,?)",sample)
    con.commit(); con.close()

def login_required(*roles):
    def deco(fn):
      @wraps(fn)
      def wrapped(*args,**kwargs):
        if not session.get("user_id"): return redirect(url_for("login"))
        if roles and session.get("role") not in roles: return "Forbidden",403
        return fn(*args,**kwargs)
      return wrapped
    return deco

@app.route("/")
def home():
    return render_template("home.html")

@app.route("/menu/<token>")
def menu(token):
    con=db(); table=con.execute("SELECT * FROM tables WHERE token=? AND active=1",(token,)).fetchone()
    if not table: con.close(); return "Invalid or inactive table QR",404
    items=con.execute("SELECT * FROM menu_items WHERE available=1 ORDER BY category,name").fetchall()
    con.close()
    return render_template("menu.html",table=table,items=items)

@app.route("/api/order",methods=["POST"])
def create_order():
    data=request.get_json(silent=True) or {}
    token=data.get("table_token","")
    cart=data.get("items",[])
    if not isinstance(cart,list) or not cart: return jsonify(error="Your cart is empty."),400
    con=db()
    table=con.execute("SELECT * FROM tables WHERE token=? AND active=1",(token,)).fetchone()
    if not table: con.close(); return jsonify(error="Invalid table QR."),400
    try:
      total=0; prepared=[]
      for row in cart:
        item=con.execute("SELECT * FROM menu_items WHERE id=? AND available=1",(int(row.get("id",0)),)).fetchone()
        qty=int(row.get("quantity",0))
        if not item or qty<1 or qty>20: raise ValueError("Invalid item or quantity.")
        total += item["price"]*qty
        prepared.append((item,qty,str(row.get("notes",""))[:180]))
      cur=con.execute("INSERT INTO orders(table_id,customer_name,total,notes,created_at) VALUES(?,?,?,?,?)",
        (table["id"],str(data.get("customer_name","Guest"))[:80],round(total,2),"",datetime.utcnow().isoformat(timespec="seconds")))
      oid=cur.lastrowid
      for item,qty,note in prepared:
        con.execute("INSERT INTO order_items(order_id,menu_item_id,item_name,quantity,unit_price,notes) VALUES(?,?,?,?,?,?)",
          (oid,item["id"],item["name"],qty,item["price"],note))
      con.commit()
      return jsonify(ok=True,order_id=oid,total=round(total,2)),201
    except (ValueError,TypeError) as e:
      con.rollback(); return jsonify(error=str(e)),400
    finally: con.close()

@app.route("/api/order/<int:oid>")
def order_status(oid):
    con=db()
    order=con.execute("SELECT id,status,total,created_at FROM orders WHERE id=?",(oid,)).fetchone()
    con.close()
    if not order: return jsonify(error="Order not found"),404
    return jsonify(dict(order))

@app.route("/api/service-request",methods=["POST"])
def service_request():
    data=request.get_json(silent=True) or {}
    con=db(); table=con.execute("SELECT * FROM tables WHERE token=? AND active=1",(data.get("table_token",""),)).fetchone()
    if not table: con.close(); return jsonify(error="Invalid table."),400
    kind=data.get("type","Call waiter")
    if kind not in ("Call waiter","Request bill","Need assistance"): con.close(); return jsonify(error="Invalid request"),400
    con.execute("INSERT INTO service_requests(table_id,request_type,created_at) VALUES(?,?,?)",
      (table["id"],kind,datetime.utcnow().isoformat(timespec="seconds")))
    con.commit(); con.close()
    return jsonify(ok=True,message="Your request has been sent.")

@app.route("/api/pay",methods=["POST"])
def demo_pay():
    data=request.get_json(silent=True) or {}
    try: oid=int(data.get("order_id",0))
    except (TypeError,ValueError): return jsonify(error="Invalid order"),400
    method=data.get("method","Demo")
    if method not in ("Cash at counter","UPI demo","Card demo"): return jsonify(error="Invalid payment method"),400
    con=db(); order=con.execute("SELECT * FROM orders WHERE id=?",(oid,)).fetchone()
    if not order: con.close(); return jsonify(error="Order not found"),404
    con.execute("INSERT INTO payments(order_id,amount,method,created_at) VALUES(?,?,?,?)",
      (oid,order["total"],method,datetime.utcnow().isoformat(timespec="seconds")))
    con.commit(); con.close()
    return jsonify(ok=True,message="Demo payment recorded. No money was charged.")

@app.route("/api/review",methods=["POST"])
def review():
    data=request.get_json(silent=True) or {}
    try: oid=int(data.get("order_id",0)); rating=int(data.get("rating",0))
    except (TypeError,ValueError): return jsonify(error="Invalid review"),400
    if rating not in range(1,6): return jsonify(error="Rating must be 1 to 5"),400
    con=db(); exists=con.execute("SELECT id FROM orders WHERE id=?",(oid,)).fetchone()
    if not exists: con.close(); return jsonify(error="Order not found"),404
    con.execute("INSERT INTO reviews(order_id,rating,comment,created_at) VALUES(?,?,?,?)",
      (oid,rating,str(data.get("comment",""))[:500],datetime.utcnow().isoformat(timespec="seconds")))
    con.commit(); con.close(); return jsonify(ok=True)

@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
      con=db(); user=con.execute("SELECT * FROM users WHERE username=?",(request.form.get("username",""),)).fetchone(); con.close()
      if user and check_password_hash(user["password_hash"],request.form.get("password","")):
        session.update(user_id=user["id"],username=user["username"],role=user["role"])
        return redirect(url_for("dashboard"))
      flash("Incorrect username or password.")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("home"))

@app.route("/dashboard")
@login_required("admin","kitchen","waiter")
def dashboard():
    return render_template("dashboard.html",role=session["role"],username=session["username"])

@app.route("/admin/table/<int:table_id>/qr.png")
@login_required("admin")
def table_qr_png(table_id):
    con=db(); t=con.execute("SELECT * FROM tables WHERE id=?",(table_id,)).fetchone(); con.close()
    if not t: return "Not found",404
    import qrcode
    target=request.url_root.rstrip("/") + url_for("menu",token=t["token"])
    img=qrcode.make(target)
    buf=io.BytesIO(); img.save(buf,format="PNG"); buf.seek(0)
    return send_file(buf,mimetype="image/png",download_name=f"table-{table_id}-qr.png")

@app.route("/api/dashboard")
@login_required("admin","kitchen","waiter")
def dashboard_data():
    con=db()
    orders=con.execute("""SELECT o.*,t.name table_name FROM orders o JOIN tables t ON t.id=o.table_id
       ORDER BY CASE o.status WHEN 'Pending' THEN 0 WHEN 'Preparing' THEN 1 WHEN 'Ready' THEN 2 ELSE 3 END, o.id DESC LIMIT 80""").fetchall()
    reqs=con.execute("""SELECT r.*,t.name table_name FROM service_requests r JOIN tables t ON t.id=r.table_id
       WHERE r.status='Open' ORDER BY r.id DESC""").fetchall()
    stats={"orders":con.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
      "revenue":con.execute("SELECT COALESCE(SUM(amount),0) FROM payments").fetchone()[0],
      "pending":con.execute("SELECT COUNT(*) FROM orders WHERE status IN ('Pending','Preparing')").fetchone()[0],
      "tables":con.execute("SELECT COUNT(*) FROM tables").fetchone()[0]}
    items=con.execute("SELECT * FROM menu_items ORDER BY category,name").fetchall() if session["role"]=="admin" else []
    tables=con.execute("SELECT * FROM tables ORDER BY id").fetchall() if session["role"]=="admin" else []
    order_items=con.execute("SELECT order_id,item_name,quantity FROM order_items ORDER BY id").fetchall()
    con.close()
    return jsonify(orders=[dict(x) for x in orders],requests=[dict(x) for x in reqs],stats=stats,
      items=[dict(x) for x in items],tables=[dict(x) for x in tables],
      order_items=[dict(x) for x in order_items])

@app.route("/api/order/<int:oid>/status",methods=["POST"])
@login_required("admin","kitchen")
def update_status(oid):
    status=(request.get_json(silent=True) or {}).get("status")
    if status not in ("Pending","Preparing","Ready","Completed","Cancelled"): return jsonify(error="Invalid status"),400
    con=db(); cur=con.execute("UPDATE orders SET status=? WHERE id=?",(status,oid)); con.commit(); con.close()
    if not cur.rowcount: return jsonify(error="Order not found"),404
    return jsonify(ok=True)

@app.route("/api/request/<int:rid>/close",methods=["POST"])
@login_required("admin","waiter")
def close_request(rid):
    con=db(); cur=con.execute("UPDATE service_requests SET status='Closed' WHERE id=?",(rid,)); con.commit(); con.close()
    if not cur.rowcount: return jsonify(error="Request not found"),404
    return jsonify(ok=True)

@app.route("/api/menu",methods=["POST"])
@login_required("admin")
def add_menu_item():
    d=request.get_json(silent=True) or {}
    try:
      name=str(d["name"]).strip(); category=str(d["category"]).strip(); price=float(d["price"])
      if not name or not category or price<=0: raise ValueError()
    except (KeyError,ValueError,TypeError): return jsonify(error="Enter valid name, category and positive price."),400
    con=db(); con.execute("INSERT INTO menu_items(name,category,description,price,image) VALUES(?,?,?,?,?)",
      (name[:100],category[:50],str(d.get("description",""))[:200],price,str(d.get("image","🍽️"))[:10]))
    con.commit(); con.close(); return jsonify(ok=True)

@app.route("/api/menu/<int:item_id>/availability",methods=["POST"])
@login_required("admin")
def menu_availability(item_id):
    d=request.get_json(silent=True) or {}; available=1 if d.get("available") else 0
    con=db(); cur=con.execute("UPDATE menu_items SET available=? WHERE id=?",(available,item_id)); con.commit(); con.close()
    if not cur.rowcount: return jsonify(error="Item not found"),404
    return jsonify(ok=True)

@app.route("/api/table/<int:table_id>/qr")
@login_required("admin")
def table_qr(table_id):
    con=db(); t=con.execute("SELECT * FROM tables WHERE id=?",(table_id,)).fetchone(); con.close()
    if not t: return "Not found",404
    return redirect(url_for("menu",token=t["token"]))

@app.route("/health")
def health(): return jsonify(status="ok",app="SmartServe")

with app.app_context(): init_db()

if __name__=="__main__":
    app.run(host="127.0.0.1",port=int(os.environ.get("PORT",5000)),debug=True)
