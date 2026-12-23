from werkzeug.middleware.proxy_fix import ProxyFix
from app import create_app
from app.initial_records import load_initial_records

app = create_app()
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
with app.app_context():
    load_initial_records()


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=app.config["PORT"],
        debug=app.config["DEBUG"],
    )
