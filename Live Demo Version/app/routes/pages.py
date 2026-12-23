from flask import render_template

from app.routes import web_blueprint


@web_blueprint.get("/")
def home():
    return render_template("index.html")
