"""Catalogue presentation and staff movie-metadata workflow."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.extensions import db
from app.models import Genre, Movie
from app.services.scheduling import create_screening
from app.utils.time import utc_now
from tests.support import login, make_room, make_user


def _film(title: str, *, rating: str, certificate: str, tagline: str, genre: Genre | None = None) -> Movie:
    movie = Movie(
        title=title,
        duration_minutes=132,
        description=f"The story behind {title}.",
        tagline=tagline,
        release_date=date(2024, 5, 1),
        rating=Decimal(rating),
        certificate=certificate,
        status="ACTIVE",
    )
    if genre is not None:
        movie.genres = [genre]
    db.session.add(movie)
    db.session.flush()
    return movie


def _screen(movie: Movie) -> None:
    room = make_room(name=f"Hall {movie.id}")
    create_screening(
        movie_id=movie.id,
        auditorium_id=room.id,
        start_at=(utc_now() + timedelta(days=1)).replace(microsecond=0),
        base_price=Decimal("60.00"),
    )


def test_homepage_shows_rated_films_with_certificate(app, client):
    genre = Genre(name="Sci-Fi")
    db.session.add(genre)
    db.session.flush()
    movie = _film(
        "The Odyssey",
        rating="8.6",
        certificate="PG-13",
        tagline="The journey home is only the beginning.",
        genre=genre,
    )
    _screen(movie)
    db.session.commit()

    page = client.get("/")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "The Odyssey" in html
    assert "★ 8.6" in html
    assert "PG-13" in html


def test_movie_detail_renders_tagline_rating_and_certificate(app, client):
    movie = _film(
        "Interstellar",
        rating="8.7",
        certificate="PG-13",
        tagline="Beyond the known world, a family waits for a signal.",
    )
    db.session.commit()

    page = client.get(f"/movies/{movie.id}")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Interstellar" in html
    assert "★ 8.7 / 10" in html
    assert "PG-13" in html
    assert "Beyond the known world" in html


def test_missing_movie_and_screening_return_404(app, client):
    assert client.get("/movies/999999").status_code == 404
    assert client.get("/screenings/999999/seats").status_code == 404


def test_staff_can_create_movie_with_metadata_and_new_genre(app, client):
    staff = make_user("catalogue-staff", role="STAFF")
    genre = Genre(name="Action")
    db.session.add(genre)
    db.session.commit()
    login(client, staff.username)

    response = client.post(
        "/admin/movies/new",
        data={
            "title": "Dune: Part Two",
            "duration_minutes": "166",
            "description": "A heir unites with the desert people.",
            "tagline": "Long live the fighters.",
            "release_date": "2024-03-01",
            "rating": "8.6",
            "certificate": "pg-13",
            "status": "ACTIVE",
            "genre_ids": [str(genre.id)],
            "new_genres": "Space Opera",
        },
        follow_redirects=False,
    )
    assert response.status_code == 302

    movie = db.session.execute(
        select(Movie).where(Movie.title == "Dune: Part Two")
    ).scalar_one()
    assert movie.rating == Decimal("8.6")
    assert movie.certificate == "PG-13"
    assert movie.tagline == "Long live the fighters."
    assert {g.name for g in movie.genres} == {"Action", "Space Opera"}


def test_movie_form_rejects_rating_above_ten(app, client):
    staff = make_user("rating-staff", role="STAFF")
    db.session.commit()
    login(client, staff.username)
    before = db.session.execute(select(func.count(Movie.id))).scalar_one()

    response = client.post(
        "/admin/movies/new",
        data={
            "title": "Impossible Rating",
            "duration_minutes": "100",
            "description": "",
            "tagline": "",
            "release_date": "",
            "rating": "10.5",
            "certificate": "PG",
            "status": "ACTIVE",
            "genre_ids": [],
            "new_genres": "",
        },
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Number must be between 0 and 10" in html
    after = db.session.execute(select(func.count(Movie.id))).scalar_one()
    assert after == before
