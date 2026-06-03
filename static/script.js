/* ==========================================================================
   Dynamic line numbers
   ========================================================================== */
function updateLineNumbers() {
    const ta = document.getElementById('codeInput');
    const ln = document.getElementById('lineNumbers');
    if (!ta || !ln) return;
    const count = ta.value.split('\n').length;
    let html = '';
    for (let i = 1; i <= Math.max(count, 10); i++) html += `<span>${i}</span>`;
    ln.innerHTML = html;
    ln.scrollTop = ta.scrollTop;
}

document.addEventListener('DOMContentLoaded', () => {
    const ta = document.getElementById('codeInput');
    if (!ta) return;
    ta.addEventListener('input', updateLineNumbers);
    ta.addEventListener('scroll', () => {
        const ln = document.getElementById('lineNumbers');
        if (ln) ln.scrollTop = ta.scrollTop;
    });
    updateLineNumbers();
});

/* ==========================================================================
   AST Tree renderer
   ========================================================================== */
function renderAstNode(node, key) {
    const label = (key !== null && key !== undefined)
        ? `<span class="tk-key">${key}:</span> ` : '';

    if (node === null || node === undefined)
        return `<li><span class="tk-null">${label}null</span></li>`;

    if (typeof node !== 'object')
        return `<li><span class="tk-val">${label}<em>${node}</em></span></li>`;

    if (Array.isArray(node)) {
        if (node.length === 0)
            return `<li><span class="tk-empty">${label}<span class="tk-bracket">[ ]</span></span></li>`;
        const items = node.map(v => renderAstNode(v, null)).join('');
        return `<li>
            <span class="tk-arr tk-toggle" onclick="toggleNode(this)">
                <span class="tk-caret">▾</span>${label}<span class="tk-bracket">[${node.length}]</span>
            </span>
            <ul>${items}</ul>
        </li>`;
    }

    const nodeType = node.node;
    const entries  = Object.entries(node).filter(([k]) => k !== 'node');
    const children = entries.map(([k, v]) => renderAstNode(v, k)).join('');
    const cls = nodeType
        ? `tk-node tk-node-${nodeType.toLowerCase()}`
        : 'tk-node tk-node-generic';
    const typeLabel = nodeType
        ? `<span class="tk-type">${nodeType}</span>`
        : '<span class="tk-type">{ }</span>';

    return `<li>
        <span class="${cls} tk-toggle" onclick="toggleNode(this)">
            <span class="tk-caret">${children ? '▾' : '·'}</span>${label}${typeLabel}
        </span>
        ${children ? `<ul>${children}</ul>` : ''}
    </li>`;
}

function toggleNode(el) {
    el.parentElement.classList.toggle('tk-collapsed');
    const c = el.querySelector('.tk-caret');
    if (c) c.textContent = el.parentElement.classList.contains('tk-collapsed') ? '▸' : '▾';
}

function buildAstTree(ast) {
    return `<ul class="ast-tree">${renderAstNode(ast, null)}</ul>`;
}

/* ==========================================================================
   Visual Parse Tree  (circles + connecting lines, NovaLang keywords)
   ========================================================================== */

/** Map an AST node to its NovaLang display label */
function novaLabel(node) {
    if (!node || typeof node !== 'object') {
        if (typeof node === 'boolean') return node ? 'yes' : 'no';
        return node === null ? 'null' : String(node);
    }
    switch (node.node) {
        case 'Program':    return 'Program';
        case 'Block':      return node._tag || '{ }';
        case 'VarDecl':    return node.kind   || 'decl';   // num, dec, word, flag …
        case 'Assignment': return '=';
        case 'Show':       return 'show';
        case 'If':         return 'check';
        case 'BinaryOp':   return node.op     || 'op';
        case 'Identifier': return node.name   || 'id';
        case 'Literal': {
            const v = node.value;
            if (typeof v === 'boolean') return v ? 'yes' : 'no';
            if (node.type === 'string') return `"${v}"`;
            return String(v);
        }
        default: return node.node || '?';
    }
}

/** Decide which CSS class a node gets (controls circle colour) */
function novaClass(node) {
    if (!node || typeof node !== 'object') return 'tvc-leaf';
    switch (node.node) {
        case 'Program':    return 'tvc-program';
        case 'VarDecl':    return 'tvc-keyword';
        case 'Assignment': return 'tvc-op';
        case 'Show':       return 'tvc-keyword';
        case 'If':         return 'tvc-cond';
        case 'BinaryOp':   return 'tvc-op';
        case 'Literal':    return 'tvc-literal';
        case 'Identifier': return 'tvc-ident';
        case 'Block':      return 'tvc-block';
        default:           return 'tvc-default';
    }
}

/** Extract the meaningful children to show under each node */
function novaChildren(node) {
    if (!node || typeof node !== 'object') return [];
    switch (node.node) {
        case 'Program':
            return node.body || [];
        case 'Block':
            return node.stmts || node.body || [];
        case 'VarDecl':
            return [
                { node: 'Identifier', name: node.name },
                ...(node.init ? [node.init] : [])
            ];
        case 'Assignment':
            return [
                { node: 'Identifier', name: node.name },
                node.value
            ].filter(Boolean);
        case 'Show':
            return node.expr ? [node.expr] : [];
        case 'If': {
            const kids = [];
            if (node.cond) kids.push(node.cond);
            if (node.then && node.then.length)
                kids.push({ node: 'Block', stmts: node.then, _tag: 'then' });
            if (node.else && node.else.length)
                kids.push({ node: 'Block', stmts: node.else, _tag: 'otherwise' });
            return kids;
        }
        case 'BinaryOp':
            return [node.left, node.right].filter(Boolean);
        default:
            return [];
    }
}

/** Recursively render one node as an <li> in the org-chart tree */
function renderVisualNode(node) {
    if (!node) return '';
    const label    = novaLabel(node);
    const children = novaChildren(node);
    const cls      = novaClass(node);
    const shape    = label.length > 6 ? 'tree-oval' : 'tree-circle';
    const tag      = node._tag
        ? `<span class="tree-tag">${node._tag}</span>` : '';

    const nodeHtml = `<div class="tree-node ${shape} ${cls}">${tag}${label}</div>`;

    if (!children.length) return `<li>${nodeHtml}</li>`;

    return `<li>
        ${nodeHtml}
        <ul>${children.map(renderVisualNode).join('')}</ul>
    </li>`;
}

/** Build the full visual tree HTML */
function buildVisualTree(ast) {
    if (!ast) return '<div class="placeholder-msg">No AST to display.</div>';
    return `<div class="tree-chart"><ul>${renderVisualNode(ast)}</ul></div>`;
}

/* ==========================================================================
   Symbol Table renderer
   ========================================================================== */
function buildSymbolTable(symbols, errors) {
    let html = '';

    // Errors banner
    if (errors && errors.length) {
        html += `<div class="sym-errors">`;
        errors.forEach(e => { html += `<div class="sym-error-row">⚠ ${e}</div>`; });
        html += `</div>`;
    }

    if (!symbols || symbols.length === 0) {
        html += `<div class="placeholder-msg">No symbols declared in this program.</div>`;
        return html;
    }

    const TYPE_COLOR = {
        int:    'sym-type-int',
        float:  'sym-type-float',
        string: 'sym-type-string',
        bool:   'sym-type-bool',
        unknown:'sym-type-unknown',
    };

    html += `<table class="sym-table">
        <thead>
            <tr>
                <th>#</th>
                <th>Name</th>
                <th>Keyword</th>
                <th>Type</th>
                <th>Value</th>
                <th>Scope</th>
            </tr>
        </thead>
        <tbody>`;

    symbols.forEach((sym, idx) => {
        const tc = TYPE_COLOR[sym.type] || 'sym-type-unknown';
        html += `<tr>
            <td class="sym-idx">${idx + 1}</td>
            <td class="sym-name"><span class="sym-ident">${sym.name}</span></td>
            <td class="sym-kind"><span class="sym-keyword">${sym.kind}</span></td>
            <td class="sym-type"><span class="sym-type-badge ${tc}">${sym.type}</span></td>
            <td class="sym-value"><code>${sym.value}</code></td>
            <td class="sym-scope"><span class="sym-scope-badge">${sym.scope}</span></td>
        </tr>`;
    });

    html += `</tbody></table>`;
    return html;
}

/* ==========================================================================
   Output tab switching (Tokens/AST  ↔  Symbol Table)
   ========================================================================== */
let _lastTabHtml   = { tokens: '', symbols: '' };   // cache last renders
let _activeOutTab  = 'tokens';

function switchOutTab(tab) {
    _activeOutTab = tab;
    document.querySelectorAll('.out-tab').forEach((b, i) => {
        b.classList.toggle('active', (i === 0 && tab === 'tokens') || (i === 1 && tab === 'symbols'));
    });
    const out = document.getElementById('tokensOutput');
    if (tab === 'tokens') {
        out.innerHTML = _lastTabHtml.tokens || `<div class="placeholder-msg">Run a phase to see output.</div>`;
        if (_lastTabHtml.tokens && _lastTabHtml.tokens.includes('token-pill')) {
            out.classList.add('token-grid'); out.classList.remove('ast-mode');
        } else if (_lastTabHtml.tokens && _lastTabHtml.tokens.includes('ast-tree')) {
            out.classList.remove('token-grid'); out.classList.add('ast-mode');
        }
    } else {
        out.classList.remove('token-grid', 'ast-mode');
        if (_lastTabHtml.symbols) {
            out.innerHTML = _lastTabHtml.symbols;
        } else {
            // Fetch symbol table on demand
            const code = document.getElementById('codeInput').value.trim();
            const mode = (document.getElementById('parserMode') || {value: 'L0'}).value;
            if (!code) {
                out.innerHTML = `<div class="placeholder-msg">Write some code first.</div>`;
                return;
            }
            out.innerHTML = `<div class="placeholder-msg">Building symbol table…</div>`;
            fetch('/symbol-table', {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                body: `code=${encodeURIComponent(code)}&parserMode=${encodeURIComponent(mode)}`
            })
            .then(async r => {
                const j = await r.json().catch(() => null);
                if (!r.ok) throw new Error((j && j.errors) ? j.errors.join('\n') : `HTTP ${r.status}`);
                return j;
            })
            .then(j => {
                const rendered = buildSymbolTable(j.symbols, j.errors);
                _lastTabHtml.symbols = rendered;
                out.innerHTML = rendered;
            })
            .catch(e => {
                out.innerHTML = `<div class="error-msg">${e.message}</div>`;
            });
        }
    }
}

/* ==========================================================================
   Phase management — single source of truth
   ========================================================================== */
const PHASE_LABELS = {
    lexical:     'Lexical Analysis',
    parsing:     'Syntax Analysis',
    semantic:    'Semantic Analysis',
    optimization:'Optimization',
    codegen:     'Code Generation',
    execution:   'Machine Execution',
};

function setActivePhase(phase) {
    // 1. Sync hidden select
    const sel = document.getElementById('phaseSelect');
    if (sel) sel.value = phase;

    // 2. Sidebar nav items
    document.querySelectorAll('.nav-item').forEach(b => {
        b.classList.toggle('active', b.getAttribute('data-phase') === phase);
    });

    // 3. Pipeline step chips
    document.querySelectorAll('.pipe-step').forEach(s => {
        s.classList.toggle('active', s.getAttribute('data-phase') === phase);
    });

    // 4. Parser mode control — visible only on parsing phase
    const pmg = document.getElementById('parserModeGroup');
    if (pmg) pmg.style.display = (phase === 'parsing') ? 'flex' : 'none';

    // 5. Status bar
    const phLabel = document.getElementById('statusPhaseLabel');
    if (phLabel) phLabel.textContent = PHASE_LABELS[phase] || phase;

    const prLabel = document.getElementById('statusParserLabel');
    if (prLabel) {
        if (phase === 'parsing') {
            const pm = document.getElementById('parserMode');
            prLabel.textContent = pm ? pm.options[pm.selectedIndex].text : '';
        } else {
            prLabel.textContent = '';
        }
    }

    // 6. Sidebar footer status
    const sf = document.getElementById('sidebarStatus');
    if (sf) sf.textContent = (PHASE_LABELS[phase] || phase) + ' Active';

    // 7. Reset output area
    const out = document.getElementById('tokensOutput');
    if (!out) return;

    if (phase === 'lexical') {
        out.classList.add('token-grid');
        out.classList.remove('ast-mode');
        out.innerHTML = `<div class="placeholder-msg">Click <strong>Compile &amp; Run</strong> to stream tokens.</div>`;
    } else if (phase === 'parsing') {
        out.classList.remove('token-grid');
        out.classList.remove('ast-mode');
        out.innerHTML = `<div class="placeholder-msg">Select a parser mode, then click <strong>Compile &amp; Run</strong>.</div>`;
    } else {
        out.classList.remove('token-grid', 'ast-mode');
        out.innerHTML = `<div class="placeholder-msg"><strong>${PHASE_LABELS[phase]}</strong>: Feature Under Construction...</div>`;
    }
}

/* ==========================================================================
   Output tab button clicks
   ========================================================================== */
document.querySelectorAll('.out-tab').forEach((btn, i) => {
    btn.addEventListener('click', () => switchOutTab(i === 0 ? 'tokens' : 'symbols'));
});

/* ==========================================================================
   Sidebar nav-item clicks
   ========================================================================== */
document.querySelectorAll('.nav-item').forEach(btn => {
    btn.addEventListener('click', () => {
        if (btn.classList.contains('disabled')) return;
        setActivePhase(btn.getAttribute('data-phase'));
    });
});

/* ==========================================================================
   Pipeline step clicks (toolbar)
   ========================================================================== */
document.querySelectorAll('.pipe-step').forEach(btn => {
    btn.addEventListener('click', () => {
        if (btn.classList.contains('disabled')) return;
        setActivePhase(btn.getAttribute('data-phase'));
    });
});

/* ==========================================================================
   Parser mode change → update status bar
   ========================================================================== */
const pmSel = document.getElementById('parserMode');
if (pmSel) {
    pmSel.addEventListener('change', () => {
        const prLabel = document.getElementById('statusParserLabel');
        if (prLabel) prLabel.textContent = pmSel.options[pmSel.selectedIndex].text;
    });
}

/* ==========================================================================
   Compile & Run form submission
   ========================================================================== */
document.getElementById('codeForm').addEventListener('submit', function (e) {
    e.preventDefault();
    const code       = document.getElementById('codeInput').value;
    const phase      = (document.getElementById('phaseSelect') || {value: 'lexical'}).value;
    const parserMode = (document.getElementById('parserMode')  || {value: 'L0'}).value;
    const out        = document.getElementById('tokensOutput');

    // Reset symbol table cache on every new run
    _lastTabHtml.symbols = '';
    // Switch to tokens tab
    switchOutTab('tokens');

    // ── Lexical ─────────────────────────────────────────────────────────
    if (phase === 'lexical') {
        out.classList.add('token-grid');
        out.classList.remove('ast-mode');
        out.innerHTML = `<div class="placeholder-msg">Tokenizing…</div>`;

        fetch('/tokenize', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: `code=${encodeURIComponent(code)}`
        })
        .then(r => { if (!r.ok) throw new Error('Network error'); return r.json(); })
        .then(tokens => {
            out.innerHTML = '';
            if (!tokens.length) {
                out.innerHTML = '<div class="placeholder-msg">No tokens found.</div>';
                _lastTabHtml.tokens = out.innerHTML;
                return;
            }
            tokens.forEach(tok => {
                const pill  = document.createElement('div');
                pill.className = 'token-pill';

                const ttype = document.createElement('span');
                const safe  = String(tok.type).replace(/[^a-zA-Z0-9_-]/g, '');
                ttype.className = `type tok-${safe}`;
                ttype.textContent = tok.type;

                const tval = document.createElement('span');
                tval.className = 'val';
                tval.textContent = tok.value;

                pill.appendChild(ttype);
                pill.appendChild(tval);
                out.appendChild(pill);
            });
        })
        .catch(err => {
            out.innerHTML = `<div class="error-msg">Error: ${err.message}</div>`;
        });

    // ── Parsing ──────────────────────────────────────────────────────────
    } else if (phase === 'parsing') {
        out.classList.remove('token-grid', 'ast-mode');
        out.innerHTML = `<div class="placeholder-msg">Parsing…</div>`;

        fetch('/parse', {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: `code=${encodeURIComponent(code)}&parserMode=${encodeURIComponent(parserMode)}`
        })
        .then(async r => {
            const j = await r.json().catch(() => null);
            if (!r.ok) throw new Error((j && j.errors) ? j.errors.join('\n') : `HTTP ${r.status}`);
            return j;
        })
        .then(j => {
            if (!j || j.ast === undefined) {
                out.innerHTML = '<div class="error-msg">No AST returned — check server logs.</div>';
                return;
            }
            out.classList.add('ast-mode');
            out.innerHTML = buildVisualTree(j.ast);
            _lastTabHtml.tokens = out.innerHTML;
        })
        .catch(e => {
            out.innerHTML = `<div class="error-msg">${e.message}</div>`;
        });

    // ── Other phases (under construction) ────────────────────────────────
    } else {
        out.classList.remove('token-grid', 'ast-mode');
        out.innerHTML = `<div class="placeholder-msg"><strong>${PHASE_LABELS[phase] || phase}</strong>: Feature Under Construction…</div>`;
    }
});

/* ==========================================================================
   Pane resizer — drag to resize editor vs output
   ========================================================================== */
document.addEventListener('DOMContentLoaded', () => {
    const resizer    = document.getElementById('paneResizer');
    const editorPane = document.getElementById('editorPane');
    const outputPane = document.getElementById('outputPane');
    const layout     = document.getElementById('editorLayout');
    if (!resizer || !editorPane || !outputPane || !layout) return;

    let dragging = false;
    let startX   = 0;
    let startEditorW = 0;

    resizer.addEventListener('mousedown', (e) => {
        dragging = true;
        startX   = e.clientX;
        startEditorW = editorPane.getBoundingClientRect().width;
        resizer.classList.add('dragging');
        document.body.style.cursor      = 'col-resize';
        document.body.style.userSelect  = 'none';
        e.preventDefault();
    });

    document.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        const delta       = e.clientX - startX;
        const totalW      = layout.getBoundingClientRect().width
                            - resizer.offsetWidth - 24; /* padding */
        const minW        = Math.max(180, totalW * 0.15);
        const maxW        = totalW * 0.85;
        const newEditorW  = Math.min(Math.max(startEditorW + delta, minW), maxW);
        const newOutputW  = totalW - newEditorW;

        editorPane.style.flex = `0 0 ${newEditorW}px`;
        outputPane.style.flex = `0 0 ${newOutputW}px`;
    });

    document.addEventListener('mouseup', () => {
        if (!dragging) return;
        dragging = false;
        resizer.classList.remove('dragging');
        document.body.style.cursor     = '';
        document.body.style.userSelect = '';
    });
});

/* ==========================================================================
   Init — hide parser mode on load (lexical is default)
   ========================================================================== */
document.addEventListener('DOMContentLoaded', () => {
    const pmg = document.getElementById('parserModeGroup');
    if (pmg) pmg.style.display = 'none';
});
