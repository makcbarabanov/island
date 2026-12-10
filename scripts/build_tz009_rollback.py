"""Generate a compatible read-only frontend from the SAME release sources.

No second frontend is maintained. Only the already tested publication renderers
are retained; the new modal/status/filter hooks are omitted in the fallback.
Run inside the rollback image build, never against the live checkout.
"""
from pathlib import Path

root=Path('/app')
source=(root/'assets/ui/fulfillment.js').read_text()
tail=source[source.index('    var oldAuthor=feedAuthorHtml;'):]
(root/'assets/ui/fulfillment-readonly.js').write_text("(function(){'use strict';var esc=escapeHtml;\n"+tail)
css=(root/'assets/ui/fulfillment.css').read_text()
(root/'assets/ui/fulfillment-readonly.css').write_text(css[css.index('.tz-help-badge'):])
p=root/'index.html'
s=p.read_text().replace('/assets/ui/fulfillment.js?', '/assets/ui/fulfillment-readonly.js?')
s=s.replace('/assets/ui/fulfillment.css?', '/assets/ui/fulfillment-readonly.css?')
p.write_text(s)
