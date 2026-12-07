"""A derive naming a system value (`@desk`) as a node's shown=: Go shows on
the desk, or on a handheld once Files is the view; Inline, the same
condition written in place, shows where Go does. Kept, a bracketed
derive over `@desk` and the state Turn writes, shows on the desk alone,
before and after the commit."""
import uitree as ui

s = ui.state(view=ui.enum("places", "files", init="places"))
ui.derive("go_shown", cond="@desk || view=files")
ui.derive("kept_shown", cond="@desk && (view=places || view=files)")


def go():
    s.view = "files"


ui.action("go", "Go", go)
ui.action("inline", "Inline", go)
ui.action("turn", "Turn", go)
ui.action("kept", "Kept", go)


def build():
    with ui.page("Derive"):
        ui.button("turn")
        ui.button("go", shown="go_shown")
        ui.button("inline", shown="@desk || view=files")
        ui.button("kept", shown="kept_shown")


def layer(engine):
    import uitree_app
    return uitree_app.app_layer("derive_sys", "Derive", build, engine=engine)
