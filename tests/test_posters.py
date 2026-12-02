"""Catalogue cover art and newest-first ordering."""
from __future__ import annotations

import io
from datetime import date
from pathlib import Path

from PIL import Image
from sqlalchemy import select

from app.extensions import db
from app.models import Movie
from tests.support import login, make_movie


def _poster_png(width: int = 600, height: int = 900) -> bytes:
    stream = io.BytesIO()
    Image.new("RGB", (width, height), (24, 32, 48)).save(stream, format="PNG")
    return stream.getvalue()


def _set_poster(movie: Movie, poster: str, released: date) -> None:
    movie.poster = poster
    movie.release_date = released
    db.session.commit()


def test_homepage_orders_newest_first_and_renders_cover(client):
    older = make_movie("Older Cover Film")
    newer = make_movie("Newest Cover Film")
    _set_poster(older, "images/posters/titanic.jpg", date(2001, 1, 1))
    _set_poster(newer, "images/posters/the-odyssey.jpg", date(2025, 1, 1))

    body = client.get("/").get_data(as_text=True)

    assert "Also showing" in body
    assert "images/posters/the-odyssey.jpg" in body
    assert "images/posters/titanic.jpg" in body
    assert body.index("Newest Cover Film") < body.index("Older Cover Film")


def test_movie_detail_shows_cover_and_falls_back_without_one(client):
    covered = make_movie("Covered Detail Film")
    covered.poster = "images/posters/oppenheimer.jpg"
    db.session.commit()

    body = client.get(f"/movies/{covered.id}").get_data(as_text=True)
    assert "Poster for Covered Detail Film" in body
    assert "images/posters/oppenheimer.jpg" in body

    bare = make_movie("Bare Detail Film")
    db.session.commit()
    body = client.get(f"/movies/{bare.id}").get_data(as_text=True)
    assert "Poster for Bare Detail Film" not in body
    assert "Bare Detail Film" in body


def test_staff_can_upload_and_remove_a_poster(client, seeded, app):
    login(client, "staff")
    response = client.post(
        "/admin/movies/new",
        data={
            "title": "Uploaded Poster Film",
            "duration_minutes": "101",
            "description": "A film used to test poster uploads.",
            "tagline": "A cover was uploaded here.",
            "release_date": "2024-06-01",
            "rating": "7.8",
            "certificate": "PG-13",
            "status": "ACTIVE",
            "poster_file": (io.BytesIO(_poster_png()), "cover.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert response.status_code == 200

    movie = db.session.execute(
        select(Movie).where(Movie.title == "Uploaded Poster Film")
    ).scalar_one()
    saved = Path(app.static_folder) / movie.poster
    try:
        assert movie.poster.startswith("uploads/posters/")
        assert saved.is_file()
        detail = client.get(f"/movies/{movie.id}").get_data(as_text=True)
        assert movie.poster in detail

        response = client.post(
            f"/admin/movies/{movie.id}/edit",
            data={
                "title": movie.title,
                "duration_minutes": str(movie.duration_minutes),
                "status": "ACTIVE",
                "certificate": movie.certificate,
                "remove_poster": "y",
            },
            follow_redirects=True,
        )
        assert response.status_code == 200
        db.session.expire_all()
        assert db.session.get(Movie, movie.id).poster == ""
        assert not saved.exists()
    finally:
        saved.unlink(missing_ok=True)


def test_renamed_non_image_is_rejected(client, seeded):
    login(client, "staff")
    response = client.post(
        "/admin/movies/new",
        data={
            "title": "Fake Poster Film",
            "duration_minutes": "101",
            "status": "ACTIVE",
            "certificate": "PG",
            "poster_file": (io.BytesIO(b"<html>not an image</html>"), "cover.jpg"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert "not a valid image" in response.get_data(as_text=True)
    assert db.session.execute(
        select(Movie).where(Movie.title == "Fake Poster Film")
    ).scalar_one_or_none() is None


def test_tiny_image_is_rejected(client, seeded):
    login(client, "staff")
    response = client.post(
        "/admin/movies/new",
        data={
            "title": "Tiny Poster Film",
            "duration_minutes": "101",
            "status": "ACTIVE",
            "certificate": "PG",
            "poster_file": (io.BytesIO(_poster_png(1, 1)), "tiny.png"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 200
    assert "at least 200×300 pixels" in response.get_data(as_text=True)


def test_upload_over_five_megabytes_returns_413(client, seeded):
    login(client, "staff")
    response = client.post(
        "/admin/movies/new",
        data={
            "title": "Huge Poster Film",
            "duration_minutes": "101",
            "status": "ACTIVE",
            "certificate": "PG",
            "poster_file": (io.BytesIO(b"x" * (5 * 1024 * 1024 + 1)), "huge.png"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 413
    assert "too large" in response.get_data(as_text=True)
