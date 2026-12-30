"""Cinema-inspired Streamlit UI for the Media Review System.

This module renders presentation state and calls the FastAPI client. Catalogue
and account workflows remain in the existing database/service layers; this UI
does not open SQLite or implement review rules directly.
"""

import html
from typing import Any

import streamlit as st

from frontend.api_client import ApiError, request_api
from time_utils import format_timestamp


st.set_page_config(
    page_title="ReelSpot | Discover something good",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="expanded",
)

THEME = """
<style>
:root {
  --page: #0c0d10;
  --panel: #15171c;
  --panel-raised: #1c1f25;
  --line: rgba(255,255,255,.09);
  --text: #f5f4f1;
  --muted: #a4a6ad;
  --gold: #f3b84b;
  --gold-soft: #ffda8c;
}

.stApp, [data-testid="stAppViewContainer"] {
  background: var(--page);
  color: var(--text);
  font-family: 'Segoe UI', Arial, sans-serif;
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMain"] .block-container {
  max-width: 1440px;
  padding: 2rem 3rem 4rem;
}
[data-testid="stSidebar"] {
  background: #111216;
  border-right: 1px solid var(--line);
}
[data-testid="stSidebar"] > div:first-child { padding-top: 1.5rem; }
[data-testid="stSidebar"] [data-testid="stRadio"] label {
  border-radius: 10px;
  padding: .3rem .55rem;
}
[data-testid="stSidebar"] [data-testid="stRadio"] label:hover {
  background: rgba(255,255,255,.055);
}
h1, h2, h3, [data-testid="stMetricValue"] {
  font-family: 'Segoe UI', Arial, sans-serif !important;
  letter-spacing: -.035em;
}
h1 { color: var(--text); font-weight: 800 !important; }
h2, h3 { color: var(--text); font-weight: 700 !important; }
p, label, [data-testid="stCaptionContainer"] { color: var(--muted); }
[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input,
[data-testid="stTextArea"] textarea {
  background: #181a20;
  border: 1px solid var(--line);
  border-radius: 11px;
  color: var(--text);
  min-height: 2.85rem;
}
[data-testid="stTextInput"] input:focus,
[data-testid="stTextArea"] textarea:focus {
  border-color: rgba(243,184,75,.7);
  box-shadow: 0 0 0 1px rgba(243,184,75,.25);
}
[data-testid="stButton"] button,
[data-testid="stFormSubmitButton"] button {
  border-radius: 10px;
  min-height: 2.7rem;
  font-weight: 650;
  transition: transform .16s ease, border-color .16s ease, background .16s ease;
}
[data-testid="stButton"] button:hover,
[data-testid="stFormSubmitButton"] button:hover {
  border-color: rgba(243,184,75,.7);
  transform: translateY(-1px);
}
[data-testid="stFormSubmitButton"] button[kind="primary"],
[data-testid="stButton"] button[kind="primary"] {
  background: var(--gold);
  border-color: var(--gold);
  color: #17130b;
}
[data-testid="stFormSubmitButton"] button[kind="primary"]:hover,
[data-testid="stButton"] button[kind="primary"]:hover {
  background: var(--gold-soft);
  border-color: var(--gold-soft);
  color: #17130b;
}
[data-testid="stTabs"] [role="tab"] {
  color: var(--muted);
  font-weight: 600;
}
[data-testid="stTabs"] [aria-selected="true"] { color: var(--gold-soft); }
[data-testid="stAlert"] { border-radius: 12px; }

.brand-lockup {
  align-items: center;
  color: var(--text);
  display: flex;
  font: 800 1.1rem 'Segoe UI', sans-serif;
  gap: .65rem;
  letter-spacing: -.04em;
  margin: 0 0 1.7rem .45rem;
}
.brand-icon {
  align-items: center;
  background: var(--gold);
  border-radius: 10px;
  color: #17130b;
  display: inline-flex;
  font-size: 1rem;
  height: 2rem;
  justify-content: center;
  width: 2rem;
}
.eyebrow {
  color: var(--gold-soft);
  font-size: .73rem;
  font-weight: 700;
  letter-spacing: .15em;
  text-transform: uppercase;
}
.hero-panel {
  background:
    radial-gradient(ellipse at 82% 18%, rgba(245,174,61,.28), transparent 28%),
    radial-gradient(ellipse at 67% 110%, rgba(127,61,23,.32), transparent 40%),
    linear-gradient(112deg, #252019 0%, #171719 53%, #211b15 100%);
  border: 1px solid rgba(255,218,140,.13);
  border-radius: 22px;
  margin: .25rem 0 2.1rem;
  min-height: 245px;
  overflow: hidden;
  padding: 2.1rem 2.3rem;
  position: relative;
}
.hero-panel:after {
  border: 1px solid rgba(255,218,140,.13);
  border-radius: 50%;
  content: '';
  height: 310px;
  position: absolute;
  right: 7%;
  top: -110px;
  width: 310px;
}
.hero-title {
  color: #fffaf0;
  font: 800 clamp(2rem, 4vw, 3.35rem)/1.07 'Segoe UI', sans-serif;
  letter-spacing: -.06em;
  margin: .55rem 0 .8rem;
  max-width: 620px;
}
.hero-copy { color: #c9c4bb; font-size: 1rem; max-width: 560px; }
.hero-note {
  color: #f4d293;
  font-size: .78rem;
  font-weight: 600;
  margin-top: 1.6rem;
}
.section-heading {
  align-items: end;
  display: flex;
  justify-content: space-between;
  margin: 1.7rem 0 1rem;
}
.section-heading h2 {
  font: 700 1.45rem 'Segoe UI', sans-serif;
  letter-spacing: -.04em;
  margin: 0;
}
.section-heading p { margin: .2rem 0 0; }
.media-card {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 15px;
  margin-bottom: .35rem;
  overflow: hidden;
  padding: .65rem;
  transition: border-color .2s ease, transform .2s ease;
}
.media-card:hover {
  border-color: rgba(243,184,75,.4);
  transform: translateY(-2px);
}
.poster {
  align-items: center;
  aspect-ratio: 1.48 / 1;
  border-radius: 10px;
  display: flex;
  justify-content: center;
  overflow: hidden;
  position: relative;
}
.poster-image {
  height: 100%;
  object-fit: cover;
  position: absolute;
  width: 100%;
}
.poster-movie { background: linear-gradient(145deg, #4c3422, #1d2027 58%, #101216); }
.poster-show { background: linear-gradient(145deg, #244252, #202535 58%, #11131a); }
.poster-song {
  background: #f5f1e8;
  border: 1px solid rgba(63,48,31,.16);
}
.poster-song:after {
  background: transparent;
}
.poster-song .poster-kind,
.poster-song .poster-rank {
  background: rgba(63,48,31,.82);
  border-color: rgba(255,255,255,.22);
}
.music-icon {
  color: #8a5f27;
  font: 700 clamp(3.5rem, 7vw, 6rem) 'Segoe UI', sans-serif;
  line-height: 1;
  opacity: .78;
  position: absolute;
}
.poster-song .poster-mark,
.poster-song .poster-title {
  color: #3f301f;
  text-shadow: none;
}
.poster:after {
  background: linear-gradient(0deg, rgba(0,0,0,.7), transparent 60%);
  content: '';
  inset: 0;
  position: absolute;
}
.poster-kind, .poster-rank {
  background: rgba(9,10,12,.48);
  border: 1px solid rgba(255,255,255,.15);
  border-radius: 20px;
  color: #f8f4ec;
  font-size: .63rem;
  font-weight: 700;
  letter-spacing: .1em;
  padding: .3rem .55rem;
  position: absolute;
  top: .7rem;
  z-index: 1;
}
.poster-kind { left: .7rem; }
.poster-rank { right: .7rem; }
.poster-mark {
  color: rgba(255,255,255,.16);
  font: 800 clamp(3rem, 6vw, 5rem) 'Segoe UI', sans-serif;
  letter-spacing: -.09em;
  position: absolute;
}
.poster-title {
  bottom: .75rem;
  color: white;
  font: 700 1.05rem 'Segoe UI', sans-serif;
  left: .8rem;
  letter-spacing: -.03em;
  overflow: hidden;
  position: absolute;
  right: .8rem;
  text-overflow: ellipsis;
  white-space: nowrap;
  z-index: 1;
}
.poster-footer {
  color: #bcb8b0;
  display: flex;
  font-size: .75rem;
  justify-content: space-between;
  padding: .72rem .18rem .28rem;
}
.poster-rating { color: var(--gold-soft); font-weight: 700; }
.detail-panel {
  background: linear-gradient(135deg, #1c1d21, #121317);
  border: 1px solid var(--line);
  border-radius: 18px;
  padding: 1.4rem;
}
.review-card {
  background: #15171b;
  border: 1px solid var(--line);
  border-radius: 12px;
  margin: .65rem 0;
  padding: 1rem 1.1rem;
}
.review-score { color: var(--gold-soft); font-weight: 700; }
.empty-state {
  background: var(--panel);
  border: 1px dashed rgba(255,255,255,.16);
  border-radius: 15px;
  color: var(--muted);
  padding: 2rem;
  text-align: center;
}
@media (max-width: 760px) {
  [data-testid="stMain"] .block-container { padding: 1.2rem 1rem 3rem; }
  .hero-panel { min-height: 215px; padding: 1.45rem; }
  .hero-panel:after { right: -25%; }
}
</style>
"""

CATEGORY_NAMES = {
    "movie": "MOVIE",
    "web_show": "SERIES",
    "song": "MUSIC",
}
CATEGORY_CLASSES = {
    "movie": "poster-movie",
    "web_show": "poster-show",
    "song": "poster-song",
}


def apply_theme() -> None:
    st.markdown(THEME, unsafe_allow_html=True)


def api_call(
    path: str,
    *,
    method: str = "GET",
    authenticated: bool = True,
    **request_options: Any,
) -> Any:
    """Show API errors in the UI and discard expired login state."""
    token = st.session_state.get("access_token") if authenticated else None
    try:
        return request_api(path, method=method, token=token, **request_options)
    except ApiError as error:
        if error.status_code == 401:
            st.session_state.pop("access_token", None)
            st.session_state.pop("user_id", None)
            st.session_state.pop("user_name", None)
        st.error(error.detail)
        return None


def store_login(session: dict[str, Any]) -> None:
    st.session_state["access_token"] = session["access_token"]
    st.session_state["user_id"] = session["user_id"]
    st.session_state["user_name"] = session["name"]


def section_heading(title: str, subtitle: str | None = None) -> None:
    description = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    st.markdown(
        f'<div class="section-heading"><div><h2>{html.escape(title)}</h2>'
        f"{description}</div></div>",
        unsafe_allow_html=True,
    )


def poster_card(item: dict[str, Any], rank: int | None = None) -> str:
    """Build a safe artwork tile from catalogue fields."""
    title = html.escape(str(item.get("title", "Untitled")))
    category = str(item.get("category", "movie"))
    category_name = CATEGORY_NAMES.get(category, "MEDIA")
    category_class = CATEGORY_CLASSES.get(category, "poster-movie")
    mark = html.escape((str(item.get("title", "M")).strip() or "M")[0].upper())
    rank_badge = f'<span class="poster-rank">#{rank}</span>' if rank else ""
    rating = item.get("average_rating")
    rating_text = f"★ {float(rating):.1f}" if rating is not None else "NEW"
    reviews = int(item.get("review_count", 0) or 0)
    review_text = f"{reviews} reviews" if reviews else "Be the first to rate"
    year = html.escape(str(item.get("release_year") or ""))
    poster_url = html.escape(str(item.get("poster_url") or ""), quote=True)
    if category == "song":
        poster_image = '<span class="music-icon" aria-hidden="true">♪</span>'
    else:
        poster_image = (
            f'<img class="poster-image" src="{poster_url}" alt="{title}" loading="lazy">'
            if poster_url
            else ""
        )
    return (
        '<div class="media-card">'
        f'<div class="poster {category_class}">'
        f"{poster_image}"
        f'<span class="poster-kind">{category_name}</span>{rank_badge}'
        f'<span class="poster-mark">{mark}</span>'
        f'<span class="poster-title">{title}</span></div>'
        f'<div class="poster-footer"><span class="poster-rating">{rating_text}</span>'
        f"<span>{year}</span></div>"
        f'<div class="poster-footer" style="padding-top:0">'
        f"<span>{review_text}</span></div></div>"
    )


def show_sidebar() -> str:
    st.sidebar.markdown(
        '<div class="brand-lockup"><span class="brand-icon">▶</span> ReelSpot</div>',
        unsafe_allow_html=True,
    )
    st.sidebar.markdown(
        '<p class="eyebrow" style="margin-left:.5rem">YOUR CINEMA GUIDE</p>',
        unsafe_allow_html=True,
    )
    pages = ["Discover", "Top rated"]
    if st.session_state.get("access_token"):
        pages.append("My space")
        st.sidebar.markdown("---")
        st.sidebar.markdown(
            f"Signed in as **{html.escape(st.session_state.get('user_name', 'User'))}**"
        )
        if st.sidebar.button("Log out", use_container_width=True):
            api_call("/api/auth/logout", method="POST")
            for key in ("access_token", "user_id", "user_name"):
                st.session_state.pop(key, None)
            st.rerun()
    else:
        pages.append("Log in")
    st.sidebar.markdown("---")
    if st.session_state.get("active_page") not in pages:
        st.session_state["active_page"] = pages[0]
    page = st.sidebar.radio(
        "EXPLORE",
        pages,
        label_visibility="visible",
        key="active_page",
    )
    st.sidebar.markdown("---")
    st.sidebar.caption("Find a story for tonight.")
    return page


def show_hero(media_count: int) -> None:
    st.markdown(
        '<div class="hero-panel">'
        '<div class="eyebrow">YOUR NEXT FAVORITE IS HERE</div>'
        '<div class="hero-title">Find a story<br>worth staying in for.</div>'
        '<div class="hero-copy">Explore movies, series and music picked by people '
        'who love them as much as you do.</div>'
        f'<div class="hero-note">{media_count} titles to discover&nbsp; · &nbsp;'
        'Reviews from your community</div></div>',
        unsafe_allow_html=True,
    )


def show_authentication() -> None:
    st.markdown(
        '<div class="eyebrow">WELCOME TO REELSPOT</div>'
        '<h1 style="margin:.45rem 0 .3rem">Your seat is waiting.</h1>'
        '<p>Sign in to save favorites, share reviews and get recommendations.</p>',
        unsafe_allow_html=True,
    )
    _, form_column, _ = st.columns([1, 1.35, 1])
    with form_column:
        with st.container(border=True):
            login_tab, register_tab = st.tabs(["Sign in", "Create account"])
            with login_tab:
                with st.form("login_form"):
                    user_id = st.number_input("User ID", min_value=1, step=1)
                    password = st.text_input("Password", type="password")
                    submitted = st.form_submit_button(
                        "Sign in", type="primary", use_container_width=True
                    )
                if submitted:
                    session = api_call(
                        "/api/auth/login",
                        method="POST",
                        authenticated=False,
                        json={"user_id": int(user_id), "password": password},
                    )
                    if session:
                        store_login(session)
                        st.rerun()
            with register_tab:
                with st.form("register_form"):
                    name = st.text_input("Name")
                    new_password = st.text_input("Password", type="password")
                    submitted = st.form_submit_button(
                        "Create account", type="primary", use_container_width=True
                    )
                if submitted:
                    session = api_call(
                        "/api/auth/register",
                        method="POST",
                        authenticated=False,
                        json={"name": name, "password": new_password},
                    )
                    if session:
                        store_login(session)
                        st.success(f"Account ready. Your user ID is {session['user_id']}.")
                        st.rerun()


def show_media_detail(media_id: int) -> None:
    if st.button("← Back to discovery"):
        st.session_state.pop("selected_media_id", None)
        st.rerun()

    details = api_call(
        f"/api/media/{media_id}/reviews",
        authenticated=False,
    )
    if not details:
        return
    media = {**details["media"], **details}
    title = html.escape(str(media["title"]))
    category = CATEGORY_NAMES.get(media["category"], "MEDIA")
    left, right = st.columns([1, 2.2], gap="large")
    with left:
        st.markdown(poster_card(media), unsafe_allow_html=True)
    with right:
        st.markdown(
            f'<div class="eyebrow">{category} · '
            f'{html.escape(str(media.get("release_year") or "Year unknown"))}</div>'
            f'<h1 style="margin:.4rem 0">{title}</h1>',
            unsafe_allow_html=True,
        )
        st.write(media.get("description") or "A new title to discover.")
        rating = media.get("rating") or {}
        average = rating.get("average_rating")
        metric, count = st.columns(2)
        metric.metric(
            "COMMUNITY RATING",
            f"★ {average:.1f} / 5" if average is not None else "Not rated",
        )
        count.metric("REVIEWS", rating.get("review_count", 0))

        if st.session_state.get("access_token"):
            favorite_col, _ = st.columns([1, 2])
            if favorite_col.button(
                "♡  Add to favorites", key=f"favorite-{media_id}"
            ):
                result = api_call(f"/api/me/favorites/{media_id}", method="POST")
                if result is not None:
                    st.success(
                        "Added to your favorites."
                        if result["added"]
                        else "Already in your favorites."
                    )
            with st.form(f"review-{media_id}"):
                rating_value = st.number_input(
                    "Your rating",
                    min_value=1.0,
                    max_value=5.0,
                    value=5.0,
                    step=0.1,
                    format="%.1f",
                )
                comment = st.text_area(
                    "Your review",
                    placeholder="What did you think?",
                    max_chars=2000,
                )
                submitted = st.form_submit_button("Post review", type="primary")
            if submitted:
                review = api_call(
                    f"/api/media/{media_id}/reviews",
                    method="POST",
                    json={"rating": rating_value, "comment": comment},
                )
                if review:
                    st.success("Your review is live.")
                    st.rerun()
        else:
            st.info("Sign in to rate, review and save this title.")

    section_heading("Community reviews", "Thoughts from other members")
    reviews = media.get("reviews", [])
    if not reviews:
        st.markdown(
            '<div class="empty-state">No reviews yet. Be the first to share '
            'what you thought.</div>',
            unsafe_allow_html=True,
        )
    for review in reviews:
        comment = html.escape(str(review["comment"]))
        st.markdown(
            '<div class="review-card">'
            f'<div class="review-score">★ {review["rating"]:.1f} / 5</div>'
            f"<p>{comment or 'No written comment.'}</p>"
            f'<small>Member {review["user_id"]} · '
            f'{format_timestamp(review["created_at"])}</small></div>',
            unsafe_allow_html=True,
        )


def show_discover() -> None:
    media_items = api_call("/api/media", authenticated=False)
    if media_items is None:
        return
    show_hero(len(media_items))

    selected_id = st.session_state.get("selected_media_id")
    if selected_id is not None:
        show_media_detail(int(selected_id))
        return

    section_heading("Explore the collection", "Find something you’ll love.")
    search_col, _ = st.columns([2, 1])
    query = search_col.text_input(
        "Search titles",
        placeholder="Search movies, series or music",
        label_visibility="collapsed",
    )
    category = st.radio(
        "Filter by type",
        ["Everything", "Movies", "Series", "Music"],
        horizontal=True,
        label_visibility="collapsed",
        key="media-category-filter",
    )
    category_filter = {
        "Movies": "movie",
        "Series": "web_show",
        "Music": "song",
    }.get(category)
    filtered = [
        item
        for item in media_items
        if (not query or query.casefold() in item["title"].casefold())
        and (not category_filter or item["category"] == category_filter)
    ]
    if not filtered:
        st.markdown(
            '<div class="empty-state">No titles match that search. Try another '
            'title or category.</div>',
            unsafe_allow_html=True,
        )
        return

    rated = api_call("/api/media/top-rated", authenticated=False) or []
    ratings_by_id = {item["id"]: item for item in rated}
    cards = [
        {**item, **ratings_by_id.get(item["id"], {})}
        for item in filtered
    ]
    st.caption(f"Showing {len(cards)} title{'s' if len(cards) != 1 else ''}")
    for start in range(0, len(cards), 3):
        columns = st.columns(3, gap="large")
        for column, item in zip(columns, cards[start : start + 3]):
            with column:
                st.markdown(poster_card(item), unsafe_allow_html=True)
                if st.button(
                    "Details & reviews",
                    key=f"open-media-{item['id']}",
                    use_container_width=True,
                ):
                    st.session_state["selected_media_id"] = item["id"]
                    st.rerun()


def show_top_rated() -> None:
    st.markdown(
        '<div class="eyebrow">COMMUNITY FAVORITES</div>'
        '<h1 style="margin:.4rem 0">The highest rated.</h1>'
        '<p>Titles the community can’t stop talking about.</p>',
        unsafe_allow_html=True,
    )
    items = api_call("/api/media/top-rated", authenticated=False)
    if items is None:
        return
    if not items:
        st.markdown(
            '<div class="empty-state">No ratings yet. Browse the collection and '
            'be the first to rate a title.</div>',
            unsafe_allow_html=True,
        )
        return
    for start in range(0, len(items), 3):
        columns = st.columns(3, gap="large")
        for offset, (column, item) in enumerate(
            zip(columns, items[start : start + 3])
        ):
            with column:
                rank = start + offset + 1
                st.markdown(poster_card(item, rank), unsafe_allow_html=True)
                if st.button(
                    "Details & reviews",
                    key=f"top-media-{item['id']}",
                    use_container_width=True,
                ):
                    st.session_state["selected_media_id"] = item["id"]
                    st.session_state["navigate_to_discover"] = True
                    st.rerun()


def show_personal_pages() -> None:
    st.markdown(
        '<div class="eyebrow">YOUR REELSPOT</div>'
        '<h1 style="margin:.4rem 0">Your media space.</h1>'
        '<p>Keep track of what you love and find what to watch next.</p>',
        unsafe_allow_html=True,
    )
    recommendations_tab, reviews_tab, notifications_tab = st.tabs(
        ["For you", "Your reviews", "Notifications"]
    )

    with recommendations_tab:
        items = api_call("/api/me/recommendations")
        if items is not None:
            if not items:
                st.markdown(
                    '<div class="empty-state">Rate a few titles and we’ll help '
                    'you find your next favorite.</div>',
                    unsafe_allow_html=True,
                )
            for item in items:
                st.markdown(poster_card(item), unsafe_allow_html=True)

    with reviews_tab:
        reviews = api_call("/api/me/reviews")
        if reviews is not None:
            if not reviews:
                st.info("You haven't written any reviews yet.")
            for review in reviews:
                with st.container(border=True):
                    st.markdown(
                        f'<span class="review-score">★ {review["rating"]:.1f} / 5'
                        "</span>",
                        unsafe_allow_html=True,
                    )
                    st.write(review["comment"] or "No written comment.")
                    st.caption(
                        f"Media {review['media_id']} · "
                        f"{format_timestamp(review['created_at'])}"
                    )

    with notifications_tab:
        notifications = api_call("/api/me/notifications")
        if notifications is not None:
            unread = sum(not item["is_read"] for item in notifications)
            st.caption(f"{unread} unread")
            if not notifications:
                st.info("You're all caught up. New activity will show here.")
            for notification in notifications:
                with st.container(border=True):
                    st.markdown(f"**{notification.get('message', 'New activity')}**")
                    st.caption(format_timestamp(notification["created_at"]))
                    if not notification["is_read"] and st.button(
                        "Mark as read", key=f"notification-{notification['id']}"
                    ):
                        updated = api_call(
                            f"/api/me/notifications/{notification['id']}/read",
                            method="POST",
                        )
                        if updated:
                            st.rerun()


def main() -> None:
    apply_theme()
    if st.session_state.pop("navigate_to_discover", False):
        st.session_state["active_page"] = "Discover"
    page = show_sidebar()

    if page == "Discover":
        show_discover()
    elif page == "Top rated":
        show_top_rated()
    elif page == "My space":
        show_personal_pages()
    else:
        show_authentication()


if __name__ == "__main__":
    main()
