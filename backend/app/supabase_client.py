from supabase import Client, ClientOptions, create_client

from app.config import Settings


def get_user_supabase_client(access_token: str, settings: Settings) -> Client:
    """Create a Supabase client scoped to the authenticated user's JWT so RLS is enforced."""
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_ANON_KEY must be configured.")

    options = ClientOptions(
        headers={"Authorization": f"Bearer {access_token}"},
        persist_session=False,
        auto_refresh_token=False,
    )
    return create_client(settings.supabase_url, settings.supabase_anon_key, options=options)
