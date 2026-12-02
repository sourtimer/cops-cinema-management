"""Application factory."""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from flask import Flask, jsonify, render_template, request, url_for
from flask_wtf.csrf import CSRFError
from sqlalchemy import text

from app.config import Config
from app.extensions import csrf, db, login_manager, migrate
from app.utils.time import fmt_local, utc_now


def create_app(config_object: type | dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if config_object is not None:
        if isinstance(config_object, dict):
            app.config.update(config_object)
        else:
            app.config.from_object(config_object)

    os.makedirs(app.instance_path, exist_ok=True)
    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    login_manager.init_app(app)

    from app.models import User

    @login_manager.user_loader
    def load_user(user_id: str):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    from app import analytics, auth, booking, cinema, operations
    from app.cinema import admin as cinema_admin

    app.register_blueprint(auth.bp)
    app.register_blueprint(cinema.bp)
    app.register_blueprint(cinema_admin.bp)
    app.register_blueprint(booking.bp)
    app.register_blueprint(operations.bp)
    app.register_blueprint(analytics.bp)

    from app.cli import register_cli

    register_cli(app)

    @app.context_processor
    def inject_globals():
        def page_url(page: int) -> str:
            args = request.args.to_dict(flat=True)
            args["page"] = page
            args.update(request.view_args or {})
            return url_for(request.endpoint, **args)

        return {
            "max_seats_per_booking": app.config["MAX_SEATS_PER_BOOKING"],
            "current_year": utc_now().year,
            "now_utc": utc_now(),
            "timedelta": timedelta,
            "page_url": page_url,
        }

    @app.template_filter("localtime")
    def localtime_filter(value, fmt: str = "%Y-%m-%d %H:%M"):
        if value is None:
            return ""
        return fmt_local(value, fmt)

    @app.template_filter("money")
    def money_filter(value):
        if value is None:
            return "0.00"
        return f"{float(value):,.2f}"

    @app.template_filter("pct")
    def pct_filter(value):
        if value is None:
            return "0.0"
        return f"{float(value):.1f}"

    @app.get("/healthz")
    def healthz():
        db.session.execute(text("SELECT 1"))
        return jsonify(status="ok")

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("errors/400.html", message=getattr(error, "description", "Bad request")), 400

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def request_too_large(error):
        return render_template("errors/413.html"), 413

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        if request.accept_mimetypes.best == "application/json":
            return jsonify(error="CSRF token missing or invalid"), 400
        return render_template("errors/400.html", message=error.description), 400

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    return app
