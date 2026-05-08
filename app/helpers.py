import html

def esc(value):
    return html.escape(str(value or ""))
