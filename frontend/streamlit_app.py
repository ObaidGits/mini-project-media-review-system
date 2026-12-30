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
  --primary-color: #f3b84b;
}

.stApp, [data-testid="stAppViewContainer"] {
  background: var(--page);
  color: var(--text);
  font-family: 'Segoe UI', Arial, sans-serif;
}
.stApp { --primary-color: var(--gold); }
.st-key-global_header {
  border-bottom: 1px solid var(--line);
  margin-bottom: 1.4rem;
  padding-bottom: .9rem;
}
.st-key-global_header .st-key-header_brand button {
  background: transparent;
  border: 0;
  color: var(--text);
  font-size: 1.25rem;
  font-weight: 800;
  letter-spacing: -.04em;
}
.topbar-tagline {
  color: var(--muted);
  font-size: .75rem;
  margin: -.35rem 0 0 .1rem;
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
a { color: var(--gold-soft); }
a:hover { color: var(--gold); }
[data-testid="stRadio"] input { accent-color: var(--gold); }
[data-testid="stRadioOption"][data-selected="true"] > div > div:first-child {
  background-color: var(--gold) !important;
  border-color: var(--gold) !important;
}
[data-testid="stRadioOption"][data-selected="true"] p {
  color: var(--gold-soft);
}
[data-testid="stButtonGroup"] button[data-variant="segmented_control"] p {
  color: var(--muted) !important;
}
[data-testid="stButtonGroup"] button[data-variant="segmented_control"][aria-checked="true"] {
  background-color: rgba(243,184,75,.12) !important;
  border-color: var(--gold) !important;
  color: var(--gold-soft) !important;
}
[data-testid="stButtonGroup"] button[data-variant="segmented_control"][aria-checked="true"] p {
  color: var(--gold-soft) !important;
}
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
  background: var(--panel-raised);
  border: 1px solid #383b43;
  color: var(--text);
  border-radius: 10px;
  min-height: 2.7rem;
  font-weight: 650;
  transition: transform .16s ease, border-color .16s ease, background .16s ease;
}
[data-testid="stButton"] button p,
[data-testid="stFormSubmitButton"] button p {
  color: inherit;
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
[data-testid="stFormSubmitButton"] button[kind="primary"] p,
[data-testid="stButton"] button[kind="primary"] p {
  color: #17130b !important;
}
[data-testid="stButton"] button:focus-visible,
[data-testid="stFormSubmitButton"] button:focus-visible,
[data-testid="stTextInput"] input:focus-visible,
[data-testid="stTextArea"] textarea:focus-visible {
  outline: 2px solid var(--gold-soft);
  outline-offset: 2px;
}
[data-testid="stTabs"] [role="tab"] {
  color: var(--muted);
  font-weight: 600;
}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] {
  border-bottom-color: var(--gold) !important;
  color: var(--gold-soft);
}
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
.review-author { color: var(--text); font-weight: 700; }
.review-meta { color: var(--muted); font-size: .78rem; }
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
  .st-key-global_header [data-testid="stButton"] button {
    font-size: .82rem;
    min-height: 2.25rem;
    padding-left: .55rem;
    padding-right: .55rem;
    white-space: nowrap;
  }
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
            clear_login_state()
        if (
            error.status_code == 409
            and method == "POST"
            and path.startswith("/api/media/")
            and path.endswith("/reviews")
        ):
            st.toast(error.detail, icon=":material/error:")
        st.error(error.detail)
        return None


def clear_login_state() -> None:
    """Remove browser-local account state after logout or an expired token."""
    for key in ("access_token", "user_id", "user_name", "username"):
        st.session_state.pop(key, None)


def store_login(session: dict[str, Any]) -> None:
    st.session_state["access_token"] = session["access_token"]
    st.session_state["user_id"] = session["user_id"]
    st.session_state["user_name"] = session["name"]
    st.session_state["username"] = session["username"]
    st.session_state["show_auth"] = False


def navigate_to_page(page: str, notification_id: int | None = None) -> None:
    """Navigate from a header action and optionally focus one notification."""
    st.session_state["active_page"] = page
    st.session_state["show_auth"] = False
    if notification_id is not None:
        st.session_state["notification_focus_id"] = notification_id
    elif page != "Notifications":
        st.session_state.pop("notification_focus_id", None)
    if page == "Discover":
        st.session_state.pop("selected_media_id", None)
    st.rerun()


def choose_auth_mode(mode: str) -> None:
    """Open the account page in the requested sign-in or sign-up mode."""
    st.session_state["auth_mode"] = mode
    st.session_state["show_auth"] = True


@st.fragment(run_every="30s")
def show_header_notifications() -> None:
    """Refresh unread notifications independently of the rest of the page."""
    notifications = api_call("/api/me/notifications")
    if notifications is None:
        return
    unread = [item for item in notifications if not item["is_read"]]
    latest_id = unread[0]["id"] if unread else None
    if unread:
        st.html(
            """
            <style>
            @keyframes notification-pulse {
              0%, 100% { box-shadow: 0 0 0 0 rgba(239, 68, 68, .2); }
              50% { box-shadow: 0 0 0 5px rgba(239, 68, 68, .35); }
            }
            .st-key-header_notifications button {
              animation: notification-pulse 1.6s ease-in-out infinite;
              background: #991b1b;
              border-color: #ef4444;
              color: #fff;
            }
            @media (prefers-reduced-motion: reduce) {
              .st-key-header_notifications button { animation: none; }
            }
            </style>
            """
        )
    st.button(
        f"Notifications · {len(unread)}" if unread else "Notifications",
        key="header_notifications",
        icon=":material/notifications_active:" if unread else ":material/notifications:",
        help=(
            f"{len(unread)} unread notifications"
            if unread
            else "Open your notifications"
        ),
        on_click=navigate_to_page,
        args=("Notifications", latest_id),
    )


def show_header() -> None:
    """Render global branding and account/notification actions."""
    with st.container(key="global_header"):
        brand, actions = st.columns([1.2, 3], vertical_alignment="center")
        with brand:
            st.button(
                "ReelSpot",
                key="header_brand",
                icon=":material/movie:",
                on_click=navigate_to_page,
                args=("Discover",),
            )
            st.markdown('<div class="topbar-tagline">Stories worth sharing</div>',
                        unsafe_allow_html=True)
        with actions:
            with st.container(
                horizontal=True,
                horizontal_alignment="right",
                vertical_alignment="center",
                gap="small",
            ):
                if st.session_state.get("access_token"):
                    show_header_notifications()
                    with st.popover(
                        st.session_state.get("user_name", "Account"),
                        icon=":material/account_circle:",
                        key="header_account",
                    ):
                        st.caption(
                            f"@{st.session_state.get('username', '')} · "
                            f"User {st.session_state.get('user_id', '')}"
                        )
                        if st.button(
                            "Sign out",
                            key="header_sign_out",
                            icon=":material/logout:",
                        ):
                            api_call("/api/auth/logout", method="POST")
                            clear_login_state()
                            st.rerun()
                else:
                    st.button(
                        "Notifications",
                        key="header_notifications",
                        icon=":material/notifications:",
                        help="Sign in to view your notifications",
                        on_click=choose_auth_mode,
                        args=("Sign in",),
                    )
                    st.button(
                        "Sign in",
                        key="header_sign_in",
                        icon=":material/login:",
                        on_click=choose_auth_mode,
                        args=("Sign in",),
                    )
                    st.button(
                        "Sign up",
                        key="header_sign_up",
                        type="primary",
                        icon=":material/person_add:",
                        on_click=choose_auth_mode,
                        args=("Sign up",),
                    )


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
    pages = ["Discover", "Top rated"]
    if st.session_state.get("access_token"):
        pages.extend(
            [
                "My space",
                "Recommended for you",
                "My reviews",
                "Notifications",
            ]
        )
    st.sidebar.markdown("### ReelSpot")
    st.sidebar.caption("Discover titles and manage your space.")
    if st.session_state.get("access_token"):
        st.sidebar.markdown(
            f"Signed in as **{html.escape(st.session_state.get('user_name', 'User'))} "
            f"(@{html.escape(st.session_state.get('username', ''))})**"
        )
    st.sidebar.markdown("---")
    if st.session_state.get("active_page") not in pages:
        st.session_state["active_page"] = pages[0]
    page = st.sidebar.radio(
        "Navigate",
        pages,
        key="active_page",
    )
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
    st.button(
        "Back to browsing",
        key="back_from_auth",
        icon=":material/arrow_back:",
        on_click=navigate_to_page,
        args=("Discover",),
    )
    mode = st.segmented_control(
        "Account action",
        ["Sign in", "Sign up"],
        key="auth_mode",
        label_visibility="collapsed",
        width="content",
    )
    st.markdown(
        '<div class="eyebrow">WELCOME TO REELSPOT</div>'
        f'<h1 style="margin:.45rem 0 .3rem">'
        f'{"Your seat is waiting." if mode == "Sign in" else "Join the conversation."}'
        "</h1>"
        f'<p>{"Sign in to save favorites, share reviews and get recommendations." if mode == "Sign in" else "Create an account to review titles and follow your favorites."}</p>',
        unsafe_allow_html=True,
    )
    _, form_column, _ = st.columns([1, 1.35, 1])
    with form_column:
        with st.container(border=True):
            if mode == "Sign in":
                with st.form("login_form"):
                    identifier = st.text_input(
                        "User ID or username", required=True
                    )
                    password = st.text_input(
                        "Password", type="password", required=True
                    )
                    submitted = st.form_submit_button(
                        "Sign in",
                        type="primary",
                        width="stretch",
                        icon=":material/login:",
                    )
                if submitted:
                    login_identity = (
                        {"user_id": int(identifier)}
                        if identifier.isascii() and identifier.isdigit()
                        else {"username": identifier}
                    )
                    session = api_call(
                        "/api/auth/login",
                        method="POST",
                        authenticated=False,
                        json={**login_identity, "password": password},
                    )
                    if session:
                        store_login(session)
                        st.toast("Welcome back.", icon=":material/check_circle:")
                        st.rerun()
            elif mode == "Sign up":
                with st.form("register_form"):
                    name = st.text_input("Display name", required=True, max_chars=100)
                    username = st.text_input(
                        "Username",
                        help="3-32 characters; start with a letter.",
                        required=True,
                        max_chars=32,
                    )
                    new_password = st.text_input(
                        "Password", type="password", required=True, max_chars=1024
                    )
                    submitted = st.form_submit_button(
                        "Create account",
                        type="primary",
                        width="stretch",
                        icon=":material/person_add:",
                    )
                if submitted:
                    session = api_call(
                        "/api/auth/register",
                        method="POST",
                        authenticated=False,
                        json={
                            "name": name,
                            "username": username,
                            "password": new_password,
                        },
                    )
                    if session:
                        store_login(session)
                        st.toast(
                            f"Account ready: @{session['username']}.",
                            icon=":material/check_circle:",
                        )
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
            rating_key = f"review-rating-{media_id}"
            comment_key = f"review-comment-{media_id}"
            reset_key = f"reset-review-form-{media_id}"
            if st.session_state.pop(reset_key, False):
                st.session_state[rating_key] = None
                st.session_state[comment_key] = ""
            st.markdown("**Your rating**")
            selected_star = st.feedback("stars", key=rating_key)
            if selected_star is None:
                st.caption("Choose a rating from 1 to 5 stars.")
            else:
                selected_rating = selected_star + 1
                filled_stars = "★" * selected_rating
                empty_stars = "☆" * (5 - selected_rating)
                st.markdown(
                    f":orange[{filled_stars}]:gray[{empty_stars}] "
                    f":small[{selected_rating}/5]"
                )
            comment = st.text_area(
                "Your review",
                placeholder="What did you think?",
                max_chars=2000,
                key=comment_key,
            )
            submitted = st.button(
                "Post review",
                key=f"post-review-{media_id}",
                type="primary",
                icon=":material/rate_review:",
            )
            if submitted:
                if selected_star is None:
                    st.error("Choose a star rating before submitting.")
                    st.toast(
                        "A rating is required to post a review.",
                        icon=":material/error:",
                    )
                else:
                    review = api_call(
                        f"/api/media/{media_id}/reviews",
                        method="POST",
                        json={
                            "rating": float(selected_star + 1),
                            "comment": comment,
                        },
                    )
                    if review is not None:
                        st.session_state[reset_key] = True
                        st.toast("Your review is live.", icon=":material/check_circle:")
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
        reviewer = html.escape(str(review.get("user_name") or "Member"))
        st.markdown(
            '<div class="review-card">'
            f'<div class="review-score">★ {review["rating"]:.1f} / 5</div>'
            f"<p>{comment or 'No written comment.'}</p>"
            f'<span class="review-author">{reviewer}</span>'
            f'<div class="review-meta">{format_timestamp(review["created_at"])}</div>'
            "</div>",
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
                    width="stretch",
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
                    width="stretch",
                ):
                    st.session_state["selected_media_id"] = item["id"]
                    st.session_state["navigate_to_discover"] = True
                    st.rerun()


def show_personal_pages(page: str) -> None:
    if page == "My space":
        st.markdown(
            '<div class="eyebrow">YOUR REELSPOT</div>'
            '<h1 style="margin:.4rem 0">My space.</h1>'
            '<p>Your reviews, recommendations and activity in one place.</p>',
            unsafe_allow_html=True,
        )
        recommendation, reviews, notifications = st.columns(3)
        with recommendation:
            if st.button(
                "Recommended For You",
                key="space_recommendations",
                width="stretch",
            ):
                navigate_to_page("Recommended for you")
            st.caption("Discover picks shaped by your reviews.")
        with reviews:
            if st.button(
                "My reviews",
                key="space_reviews",
                width="stretch",
            ):
                navigate_to_page("My reviews")
            st.caption("Review and revisit your contributions.")
        with notifications:
            if st.button(
                "Notifications",
                key="space_notifications",
                width="stretch",
            ):
                navigate_to_page("Notifications")
            st.caption("See updates about titles you follow.")
        return

    if page == "Recommended for you":
        st.markdown(
            '<div class="eyebrow">BASED ON YOUR TASTE</div>'
            '<h1 style="margin:.4rem 0">Recommended For You</h1>'
            '<p>Discover titles selected from your review history.</p>',
            unsafe_allow_html=True,
        )
        items = api_call("/api/me/recommendations")
        if items is None:
            return
        if not items:
            st.markdown(
                '<div class="empty-state">Rate a few titles and we’ll help '
                'you find your next favorite.</div>',
                unsafe_allow_html=True,
            )
            return
        for start in range(0, len(items), 3):
            columns = st.columns(3, gap="large")
            for column, item in zip(columns, items[start : start + 3]):
                with column:
                    st.markdown(poster_card(item), unsafe_allow_html=True)
                    if st.button(
                        "Details & reviews",
                        key=f"recommendation-media-{item['id']}",
                        width="stretch",
                    ):
                        st.session_state["selected_media_id"] = item["id"]
                        st.session_state["active_page"] = "Discover"
                        st.rerun()
        return

    if page == "My reviews":
        st.markdown(
            '<div class="eyebrow">YOUR CONTRIBUTIONS</div>'
            '<h1 style="margin:.4rem 0">My reviews</h1>'
            '<p>Everything you have shared with the community.</p>',
            unsafe_allow_html=True,
        )
        reviews = api_call("/api/me/reviews")
        if reviews is None:
            return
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
        return

    if page == "Notifications":
        st.markdown(
            '<div class="eyebrow">YOUR ACTIVITY</div>'
            '<h1 style="margin:.4rem 0">Notifications</h1>'
            '<p>Updates about titles you follow.</p>',
            unsafe_allow_html=True,
        )
        notifications = api_call("/api/me/notifications")
        if notifications is None:
            return
        focus_id = st.session_state.pop("notification_focus_id", None)
        focused = next(
            (item for item in notifications if item["id"] == focus_id),
            None,
        )
        if focused is not None:
            notifications = [focused] + [
                item for item in notifications if item["id"] != focus_id
            ]
            st.info("Latest unread notification")
        unread = sum(not item["is_read"] for item in notifications)
        st.caption(f"{unread} unread")
        if not notifications:
            st.info("You're all caught up. New activity will show here.")
        for notification in notifications:
            with st.container(border=True):
                if notification["id"] == focus_id:
                    st.markdown("**Latest unread**")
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
    show_header()
    if st.session_state.get("show_auth"):
        show_authentication()
        return
    page = show_sidebar()

    if page == "Discover":
        show_discover()
    elif page == "Top rated":
        show_top_rated()
    elif page in {
        "My space",
        "Recommended for you",
        "My reviews",
        "Notifications",
    } and st.session_state.get("access_token"):
        show_personal_pages(page)
    else:
        show_discover()


if __name__ == "__main__":
    main()
