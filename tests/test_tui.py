import asyncio

from textual.widgets import Button, DataTable, Input, TabbedContent

from odoo_repos import timer
from odoo_repos.config import Config
from odoo_repos.tui import OdooReposApp


async def settle(app, pilot):
    for _ in range(6):
        await app.workers.wait_for_complete()
        await pilot.pause()


def test_tui(github, code, module_index, monkeypatch):
    github.repo("odoo", "odoo")
    github.repo("oca", "web")
    github.repo("oca", "sale-workflow")
    module_index(
        "18.0",
        {
            "base": {"repo": "odoo/odoo"},
            "sale_order_type": {"repo": "oca/sale-workflow", "summary": "Sale order types", "all_depends": ["base"]},
        },
    )
    calls = []
    monkeypatch.setattr(timer, "enable", lambda config, every: calls.append(("enable", every)) or ["timer enabled"])
    monkeypatch.setattr(timer, "status", lambda: {"enabled": bool(calls)})
    monkeypatch.setattr("odoo_repos.index.repo_list", lambda version: [("oca", "web"), ("oca", "sale-workflow")])
    config = code / "odoo-repos.toml"

    async def scenario():
        app = OdooReposApp(config)
        async with app.run_test(size=(160, 50)) as pilot:
            # Setup screen: same choices as init.
            # A version without a branch is refused and the form stays usable.
            app.screen.query_one("#version", Input).value = "19.1"
            app.screen.query_one("#version", Input).focus()
            await pilot.press("enter")
            await settle(app, pilot)
            assert not config.exists()
            assert not app.screen.query_one("#create", Button).disabled
            # Enter in any field creates.
            app.screen.query_one("#version", Input).value = "18.0"
            app.screen.query_one("#targets", Input).value = "oca/web"
            app.screen.query_one("#targets", Input).focus()
            await pilot.press("enter")
            await settle(app, pilot)
            assert (code / "odoo/odoo/18.0/.git").exists()
            assert (code / "oca/web/18.0/.git").exists()
            table = app.query_one("#table", DataTable)
            assert table.row_count == 2

            # `/` jumps to the filter, Escape back to the table.
            await pilot.press("/")
            assert app.focused is app.query_one("#filter", Input)
            await pilot.press("escape")
            assert app.focused is table

            # Update a row.
            github.commit("oca", "web", "18.0")
            table.focus()
            table.move_cursor(row=[str(table.get_row_at(i)[1]) for i in range(2)].index("oca/web"))
            await pilot.press("u")
            await settle(app, pilot)
            assert app.results["oca/web/18.0"].action == "updated"

            # Add a module from the index.
            app.query_one("#tabs", TabbedContent).active = "add"
            await pilot.pause()
            app.query_one("#query", Input).value = "sale"
            await settle(app, pilot)
            assert app.query_one("#add-tabs", TabbedContent).active == "add-repos"  # repositories first
            app.query_one("#add-tabs", TabbedContent).active = "add-modules"
            await pilot.pause()
            app.query_one("#modules", DataTable).focus()
            await pilot.press("space")
            assert "oca/sale-workflow: sale_order_type" in str(app.query_one("#preview").render())
            await pilot.press("a")
            await settle(app, pilot)
            assert ("oca", "sale-workflow") in Config.load(config).repos()
            assert (code / "oca/sale-workflow/18.0/.git").exists()

            # Timer toggle.
            app.query_one("#tabs", TabbedContent).active = "timer"
            await pilot.pause()
            await pilot.press("n", "e")
            await settle(app, pilot)
            assert calls == [("enable", "daily")]
            info = str(app.query_one("#timer-info").render())
            assert "e  enable" in info and str(config) in info

    asyncio.run(scenario())


def test_tabs_and_filter_stay_on_screen(code):
    """A long list scrolls inside the table, never the screen."""
    config = code / "odoo-repos.toml"
    config.write_text('versions = ["18.0"]\n[repos]\noca = [' + ", ".join(f'"r{i}"' for i in range(100)) + "]\n")

    async def scenario():
        app = OdooReposApp(config)
        async with app.run_test(size=(120, 30)) as pilot:
            await settle(app, pilot)
            table = app.query_one("#table", DataTable)
            assert table.row_count == 100
            assert table.max_scroll_y > 0
            assert app.screen.max_scroll_y == 0
            table.focus()
            await pilot.press("end")
            assert app.query_one("#filter", Input).region.y == 3

    asyncio.run(scenario())
