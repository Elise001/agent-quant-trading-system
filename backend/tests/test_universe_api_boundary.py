from fastapi.routing import APIRoute

from app.main import create_app


def test_universe_api_exposes_reads_only_and_no_sync_endpoint():
    app = create_app()
    universe_routes = [
        route
        for route in app.routes
        if isinstance(route, APIRoute)
        and (
            route.path.startswith("/api/universe")
            or route.path.startswith("/api/sectors")
            or route.path.startswith("/api/themes")
        )
    ]

    assert universe_routes
    assert all(route.methods == {"GET"} for route in universe_routes)
    assert not any("sync" in route.path.lower() for route in universe_routes)
