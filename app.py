import os
import sqlite3
from functools import wraps

from flask import (Flask, g, render_template, request, redirect,
                   url_for, session, flash)
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "shop.db")

# --- Настройки: можно менять через переменные окружения на хостинге ---
# Ник в Telegram БЕЗ собачки (или переменная TG_USERNAME)
TG_USERNAME = os.environ.get("TG_USERNAME", "username")
TG_LINK = f"https://t.me/{TG_USERNAME}"
# Секретный ключ сессий (или переменная SECRET_KEY)
SECRET_KEY = os.environ.get("SECRET_KEY", "change-me-to-random-long-string")

SECTIONS = ["Проекты", "Моды", "Лаунчеры", "Услуги"]

app = Flask(__name__)
app.secret_key = SECRET_KEY


# ---------- база данных ----------

def init_db():
    db = sqlite3.connect(DATABASE)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            section TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            price REAL NOT NULL DEFAULT 0,
            image TEXT DEFAULT ''
        );
    """)
    db.commit()
    db.close()


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


init_db()


# ---------- вспомогательное ----------

def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return get_db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


@app.context_processor
def inject_common():
    return {"sections": SECTIONS, "current_user": current_user}


# ---------- публичные страницы ----------

@app.route("/")
def catalog():
    section = request.args.get("section", "")
    db = get_db()
    if section in SECTIONS:
        items = db.execute(
            "SELECT * FROM products WHERE section=? ORDER BY id DESC", (section,)
        ).fetchall()
    else:
        items = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return render_template("catalog.html", items=items, active=section)


@app.route("/product/<int:pid>")
def product(pid):
    item = get_db().execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    if not item:
        return "Товар не найден", 404
    return render_template("product.html", item=item, tg_link=TG_LINK)


# ---------- вход админа ----------

@app.route("/register", methods=["GET", "POST"])
def register():
    db = get_db()
    if db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]:
        flash("Администратор уже зарегистрирован. Войдите в аккаунт.")
        return redirect(url_for("login"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if len(username) < 3 or len(password) < 6:
            flash("Логин — минимум 3 символа, пароль — минимум 6.")
        else:
            db.execute("INSERT INTO users(username, password_hash) VALUES(?,?)",
                       (username, generate_password_hash(password)))
            db.commit()
            flash("Аккаунт создан. Теперь войдите.")
            return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE username=?",
                                (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            return redirect(url_for("admin"))
        flash("Неверный логин или пароль.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("catalog"))


# ---------- админка ----------

@app.route("/admin")
@login_required
def admin():
    items = get_db().execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return render_template("admin.html", items=items)


@app.route("/admin/add", methods=["GET", "POST"])
@login_required
def admin_add():
    if request.method == "POST":
        save_product(None)
        flash("Товар добавлен.")
        return redirect(url_for("admin"))
    return render_template("form.html", item=None)


@app.route("/admin/edit/<int:pid>", methods=["GET", "POST"])
@login_required
def admin_edit(pid):
    db = get_db()
    item = db.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
    if not item:
        return "Товар не найден", 404
    if request.method == "POST":
        save_product(pid)
        flash("Изменения сохранены.")
        return redirect(url_for("admin"))
    return render_template("form.html", item=item)


@app.route("/admin/delete/<int:pid>", methods=["POST"])
@login_required
def admin_delete(pid):
    db = get_db()
    db.execute("DELETE FROM products WHERE id=?", (pid,))
    db.commit()
    flash("Товар удалён.")
    return redirect(url_for("admin"))


def save_product(pid):
    db = get_db()
    data = {
        "title": request.form.get("title", "").strip(),
        "section": request.form.get("section", SECTIONS[0]),
        "description": request.form.get("description", "").strip(),
        "price": float(request.form.get("price", 0) or 0),
        "image": request.form.get("image", "").strip(),
    }
    if not data["title"]:
        data["title"] = "Без названия"
    if pid is None:
        db.execute(
            "INSERT INTO products(title, section, description, price, image) "
            "VALUES(:title, :section, :description, :price, :image)", data)
    else:
        db.execute(
            "UPDATE products SET title=:title, section=:section, "
            "description=:description, price=:price, image=:image WHERE id=:id",
            {**data, "id": pid})
    db.commit()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
