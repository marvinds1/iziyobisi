import hmac
import logging
from datetime import date

from flask import Flask, abort, jsonify, render_template, request

from iziyobisi.config import DISEASES, load_config
from iziyobisi.db import DrugRepository
from iziyobisi.recommendations import Ranker, csv_path, read_rows, write_rows_atomic
from iziyobisi.sources import TrendsSource, TwitterSource

log = logging.getLogger(__name__)


def build_ranker(cfg: dict) -> Ranker:
    common = dict(
        timeout=cfg["EXTERNAL_TIMEOUT"],
        ttl=cfg["SOURCE_CACHE_TTL"],
        failure_ttl=cfg["SOURCE_FAILURE_TTL"],
    )
    twitter = TwitterSource(
        cfg["TWITTER_CONSUMER_KEY"],
        cfg["TWITTER_CONSUMER_SECRET"],
        cfg["TWITTER_ACCESS_TOKEN"],
        cfg["TWITTER_ACCESS_TOKEN_SECRET"],
        **common,
    )
    return Ranker(twitter, TrendsSource(**common), cfg["RATING_GOOGLE_SOURCE"])


def create_app(config=None, repo=None, ranker=None, today=date.today) -> Flask:
    app = Flask(__name__)
    app.config.update(load_config())
    app.config.update(config or {})
    cfg = app.config
    repo = repo or DrugRepository(cfg)
    ranker = ranker or build_ranker(cfg)

    def rows_for(name: str):
        return read_rows(csv_path(cfg["DATA_DIR"], name)) or []

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; object-src 'none'; base-uri 'self'",
        )
        return resp

    @app.get("/")
    @app.get("/start")
    def start():
        return render_template("index.html")

    @app.get("/iziyobisi")
    def home():
        return render_template("index2.html", ob=rows_for("rekomendasiawal"), diseases=DISEASES)

    @app.route("/recommendation", methods=["GET", "POST"])
    def recommendation():
        if request.method == "GET":
            return render_template("index2.html", diseases=DISEASES)
        disease = request.form.get("penyakit", "").strip().lower()
        if disease not in DISEASES:
            return render_template("index2.html", diseases=DISEASES, error=disease), 400
        return render_template("index2.html", ob=rows_for(disease), diseases=DISEASES, query=disease)

    @app.post("/admin/refresh")
    def refresh():
        token = cfg["ADMIN_TOKEN"]
        sent = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if not token or not hmac.compare_digest(sent.encode(), token.encode()):
            abort(401)
        with repo.refresh_lock() as acquired:
            if not acquired:
                return jsonify(error="refresh already running"), 409
            day = today()
            for disease in DISEASES:
                ranked = ranker.rank(repo.drugs(disease), day)
                write_rows_atomic(csv_path(cfg["DATA_DIR"], disease), ranked)
        return jsonify(status="ok", diseases=list(DISEASES))

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_app().run(host="127.0.0.1", port=5000)
