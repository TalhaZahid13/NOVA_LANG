/* ==========================================================================
   NovaLang IDE — Frontend Controller
   ========================================================================== */

'use strict';

/* ── Sample program ───────────────────────────────────────────────────────── */
const SAMPLE = `nova {
    // Variable declarations
    num age = 20;
    dec score = 95.5;
    word name = "Talha";
    letter grade = 'A';
    flag isAdult = yes;

    // Conditional statement
    check(age >= 18) {
        show("Adult — can vote!");
    } otherwise {
        show("Minor");
    }

    // While loop
    num count = 0;
    repeat(count < 5) {
        show(count);
        count++;
    }

    // For loop
    cycle(num i = 1; i <= 3; i++) {
        show(i);
    }

    // Arithmetic
    num x = 10;
    num y = 20;
    num sum = x + y;
    num product = x * y;
    show(sum);

    // Function call
    num result = add(x, y);
    show(result);

    // Constant expression (will be folded)
    num folded = 2 + 3 * 4;
    show(folded);
}
close

task add(num a, num b) {
    send a + b;
}`;

/* ── State ────────────────────────────────────────────────────────────────── */
let _activePhase  = 'lexical';
let _compileData  = null;   // last full compile result
let _activeOutTab = 0;

/* ── DOM refs (resolved after DOMContentLoaded) ───────────────────────────── */
let $codeInput, $lineNumbers, $outputBody, $outputTabs, $outputTitle,
    $btnCompile, $btnLabel, $engineDot, $engineLabel, $statusLed,
    $statusPhase, $statusInfo, $progressOverlay, $progressBar, $progressPhase;

/* ═══════════════════════════════ INIT ═══════════════════════════════════ */
document.addEventListener('DOMContentLoaded', () => {
    $codeInput       = document.getElementById('codeInput');
    $lineNumbers     = document.getElementById('lineNumbers');
    $outputBody      = document.getElementById('outputBody');
    $outputTabs      = document.getElementById('outputTabs');
    $outputTitle     = document.getElementById('outputTitle');
    $btnCompile      = document.getElementById('btnCompile');
    $btnLabel        = document.getElementById('btnLabel');
    $engineDot       = document.getElementById('engineDot');
    $engineLabel     = document.getElementById('engineLabel');
    $statusLed       = document.getElementById('statusLed');
    $statusPhase     = document.getElementById('statusPhase');
    $statusInfo      = document.getElementById('statusInfo');
    $progressOverlay = document.getElementById('progressOverlay');
    $progressBar     = document.getElementById('progressBar');
    $progressPhase   = document.getElementById('progressPhase');

    // Editor events
    $codeInput.addEventListener('input',  updateLineNumbers);
    $codeInput.addEventListener('scroll', syncScroll);
    $codeInput.addEventListener('keydown', handleTab);
    updateLineNumbers();

    // Sidebar phase buttons
    document.querySelectorAll('.phase-btn').forEach(btn => {
        btn.addEventListener('click', () => setPhase(btn.dataset.phase));
    });

    // Pipeline track nodes
    document.querySelectorAll('.pipe-node').forEach(node => {
        node.addEventListener('click', () => setPhase(node.dataset.phase));
    });

    // Compile button
    $btnCompile.addEventListener('click', runCompile);

    // Sample / Clear
    document.getElementById('btnSample').addEventListener('click', loadSample);
    document.getElementById('btnClear').addEventListener('click', () => {
        $codeInput.value = '';
        updateLineNumbers();
        _compileData = null;
        showSplash();
        resetBadges();
    });

    // Resizer
    initResizer();

    // Set initial phase display
    setPhase('lexical');
});

/* ══════════════════════════ LINE NUMBERS ════════════════════════════════ */
function updateLineNumbers() {
    const lines = $codeInput.value.split('\n');
    const count = Math.max(lines.length, 12);
    let html = '';
    for (let i = 1; i <= count; i++) html += `<span>${i}</span>`;
    $lineNumbers.innerHTML = html;
    syncScroll();
}

function syncScroll() {
    $lineNumbers.scrollTop = $codeInput.scrollTop;
}

function handleTab(e) {
    if (e.key !== 'Tab') return;
    e.preventDefault();
    const s = $codeInput.selectionStart;
    const v = $codeInput.value;
    $codeInput.value = v.substring(0, s) + '    ' + v.substring($codeInput.selectionEnd);
    $codeInput.selectionStart = $codeInput.selectionEnd = s + 4;
}

function loadSample() {
    $codeInput.value = SAMPLE;
    updateLineNumbers();
    _compileData = null;
    showSplash();
    resetBadges();
}

/* ════════════════════════════ PHASE NAV ════════════════════════════════ */
function setPhase(phase) {
    _activePhase = phase;

    document.querySelectorAll('.phase-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.phase === phase);
    });
    document.querySelectorAll('.pipe-node').forEach(n => {
        n.classList.toggle('active', n.dataset.phase === phase);
    });

    const labels = {
        lexical:      'Lexical Analysis',
        syntax:       'Syntax Analysis',
        semantic:     'Semantic Analysis',
        ir:           'IR Generation',
        optimization: 'Optimization',
        codegen:      'Code Generation',
    };
    $statusPhase.textContent = labels[phase] || phase;
    $engineLabel.textContent = (labels[phase] || phase) + ' Active';

    // If we already have compile data, render this phase
    if (_compileData) {
        renderPhase(phase, _compileData);
    } else {
        showSplash();
    }
}

/* ═══════════════════════════ COMPILE ═══════════════════════════════════ */
async function runCompile() {
    const code = $codeInput.value.trim();
    if (!code) {
        showOutputError('Editor is empty. Write some NovaLang code first.');
        return;
    }

    showProgress(true);
    setStatus('busy', 'Compiling…');
    $btnCompile.disabled = true;
    resetBadges();

    const phases = ['lexical','syntax','semantic','ir','optimization','codegen'];
    const phaseLabels = {
        lexical: 'Lexical Analysis', syntax: 'Syntax Analysis',
        semantic: 'Semantic Analysis', ir: 'IR Generation',
        optimization: 'Optimization', codegen: 'Code Generation',
    };

    try {
        // Animate progress steps
        for (let i = 0; i < phases.length; i++) {
            setPipeRunning(phases[i]);
            setProgressPhase(phaseLabels[phases[i]], ((i + 0.5) / phases.length) * 80);
            await sleep(120);
        }
        setProgressPhase('Finalising…', 90);

        const resp = await fetch('/compile', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ code }),
        });

        const data = await resp.json();
        _compileData = data;

        setProgressPhase('Done!', 100);
        await sleep(300);
        showProgress(false);

        // Update badges and pipe states
        phases.forEach(ph => {
            const phData = data.phases?.[ph];
            if (!phData) return;
            if (phData.success) {
                setPipeDone(ph);
                setBadge(ph, phData);
            } else {
                setPipeError(ph);
                setBadgeError(ph, phData);
            }
        });

        renderPhase(_activePhase, data);

        const allOk = data.success;
        setStatus(allOk ? 'ok' : 'error',
                  allOk ? 'Compilation successful' : 'Compilation completed with errors');

    } catch (err) {
        showProgress(false);
        showOutputError('Network error: ' + err.message);
        setStatus('error', 'Compilation failed');
    } finally {
        $btnCompile.disabled = false;
    }
}

/* ═══════════════════════════ RENDER DISPATCH ════════════════════════════ */
function renderPhase(phase, data) {
    const phData = data?.phases?.[phase];
    if (!phData) {
        showSplash();
        return;
    }

    switch (phase) {
        case 'lexical':      renderLexical(phData);      break;
        case 'syntax':       renderSyntax(phData);       break;
        case 'semantic':     renderSemantic(phData);      break;
        case 'ir':           renderIR(phData);            break;
        case 'optimization': renderOptimization(phData); break;
        case 'codegen':      renderCodegen(phData);       break;
    }
}

/* ── Phase 1 — Lexical ───────────────────────────────────────────────── */
function renderLexical(phData) {
    $outputTitle.textContent = '01 — Lexical Analysis';
    setTabs(['Tokens']);
    _activeOutTab = 0;

    const tokens = phData.tokens || [];
    const errors = phData.errors || [];

    let html = '';

    if (errors.length) {
        errors.forEach(e => { html += errorBanner(e); });
    }

    if (!errors.length && tokens.length) {
        html += `<div class="tag-row">
            <span class="tag tag-ok">✓ ${tokens.length} tokens</span>
            ${countByType(tokens)}
        </div>`;
    }

    if (!tokens.length) {
        html += '<div class="empty-msg">No tokens produced.</div>';
    } else {
        html += '<div class="token-grid">';
        tokens.forEach(tok => {
            const safe  = (tok.type || '').replace(/[^a-zA-Z0-9_]/g, '');
            const valStr = tok.value === true ? 'yes' : tok.value === false ? 'no' : String(tok.value);
            html += `<div class="tok-pill">
                <span class="tok-type TT-${safe}">${tok.type}</span>
                <span class="tok-val">${esc(valStr)}</span>
                <span class="tok-loc">${tok.line}:${tok.col}</span>
            </div>`;
        });
        html += '</div>';
    }

    setOutputHTML(html);
}

function countByType(tokens) {
    const counts = {};
    tokens.forEach(t => { counts[t.type] = (counts[t.type] || 0) + 1; });
    const top = Object.entries(counts)
        .sort((a,b) => b[1]-a[1])
        .slice(0, 4)
        .map(([k,v]) => `<span class="tag tag-info">${k}: ${v}</span>`)
        .join('');
    return top;
}

/* ── Phase 2 — Syntax ────────────────────────────────────────────────── */
function renderSyntax(phData) {
    $outputTitle.textContent = '02 — Syntax Analysis';
    setTabs(['Parse Tree', 'AST (JSON)'], renderSyntaxTab);
    _activeOutTab = 0;
    renderSyntaxTab(0, phData);
}

function renderSyntaxTab(tabIdx, phData) {
    phData = phData || (_compileData?.phases?.syntax);
    if (!phData) return;

    const ast    = phData.ast;
    const errors = phData.errors || [];

    let html = '';
    errors.forEach(e => { html += errorBanner(e); });

    if (!ast) {
        html += '<div class="empty-msg">No AST — fix syntax errors first.</div>';
        setOutputHTML(html);
        return;
    }

    html += `<div class="tag-row"><span class="tag tag-ok">✓ AST built</span></div>`;

    if (tabIdx === 0) {
        html += buildVisualTree(ast);
    } else {
        html += `<ul class="ast-json">${renderASTNode(ast, null)}</ul>`;
    }

    setOutputHTML(html);
}

/* Visual parse tree */
function buildVisualTree(ast) {
    if (!ast) return '<div class="empty-msg">No AST.</div>';
    return `<div style="overflow:auto"><div class="tree-chart"><ul>${renderVisualNode(ast)}</ul></div></div>`;
}

function renderVisualNode(node) {
    if (!node) return '';
    const label    = visualLabel(node);
    const cls      = visualClass(node);
    const children = visualChildren(node);
    const shape    = label.length > 7 ? 'tree-oval' : 'tree-circle';
    const tag      = node._tag ? `<span class="tree-tag">${node._tag}</span>` : '';
    const nodeHtml = `<div class="tree-node ${shape} ${cls}">${tag}${esc(label)}</div>`;
    if (!children.length) return `<li>${nodeHtml}</li>`;
    return `<li>${nodeHtml}<ul>${children.map(renderVisualNode).join('')}</ul></li>`;
}

function visualLabel(n) {
    if (!n || typeof n !== 'object') {
        if (typeof n === 'boolean') return n ? 'yes' : 'no';
        return String(n ?? 'null');
    }
    switch (n.node) {
        case 'Program':    return 'Program';
        case 'VarDecl':    return n.kind || 'decl';
        case 'Assignment': return '=';
        case 'Increment':  return n.op || '++';
        case 'Show':       return 'show';
        case 'Take':       return 'take';
        case 'Return':     return 'send';
        case 'Break':      return 'stop';
        case 'Continue':   return 'skip';
        case 'If':         return 'check';
        case 'While':      return 'repeat';
        case 'For':        return 'cycle';
        case 'FuncDecl':   return 'task';
        case 'Call':       return n.func + '()';
        case 'BinaryOp':   return n.op  || 'op';
        case 'UnaryOp':    return n.op  || 'op';
        case 'PostfixOp':  return n.op  || '++';
        case 'Identifier': return n.name || 'id';
        case 'Literal': {
            const v = n.value;
            if (typeof v === 'boolean') return v ? 'yes' : 'no';
            if (n.type === 'string') return `"${v}"`;
            return String(v);
        }
        case 'Block':      return n._tag || '{ }';
        default:           return n.node || '?';
    }
}

function visualClass(n) {
    if (!n || typeof n !== 'object') return 'tnc-default';
    switch (n.node) {
        case 'Program':              return 'tnc-program';
        case 'VarDecl': case 'FuncDecl':
        case 'Show': case 'Take':   return 'tnc-keyword';
        case 'If': case 'While': case 'For':
        case 'Return': case 'Break':
        case 'Continue':             return 'tnc-cond';
        case 'BinaryOp': case 'UnaryOp':
        case 'PostfixOp': case 'Increment':
        case 'Assignment':           return 'tnc-op';
        case 'Literal':              return 'tnc-literal';
        case 'Identifier':           return 'tnc-ident';
        case 'Block': case 'Call':  return 'tnc-block';
        default:                     return 'tnc-default';
    }
}

function visualChildren(n) {
    if (!n || typeof n !== 'object') return [];
    switch (n.node) {
        case 'Program':    return n.body || [];
        case 'Block':      return n.stmts || n.body || [];
        case 'VarDecl':
            return [
                { node: 'Identifier', name: n.name },
                ...(n.init ? [n.init] : []),
            ];
        case 'Assignment':
        case 'Increment':
            return [
                { node: 'Identifier', name: n.name },
                ...(n.value ? [n.value] : []),
            ];
        case 'Show':    return n.expr ? [n.expr] : [];
        case 'Take':    return [{ node: 'Identifier', name: n.name }];
        case 'Return':  return n.value ? [n.value] : [];
        case 'FuncDecl': {
            const kids = n.params.map(p => ({ node: 'VarDecl', kind: p.kind, name: p.name }));
            kids.push({ node: 'Block', body: n.body, _tag: 'body' });
            return kids;
        }
        case 'Call': return n.args || [];
        case 'If': {
            const kids = [n.cond];
            if (n.then?.length) kids.push({ node: 'Block', body: n.then, _tag: 'then' });
            if (n.else?.length) kids.push({ node: 'Block', body: n.else, _tag: 'otherwise' });
            return kids.filter(Boolean);
        }
        case 'While': {
            const kids = [n.cond];
            if (n.body?.length) kids.push({ node: 'Block', body: n.body, _tag: 'body' });
            return kids;
        }
        case 'For': {
            const kids = [];
            if (n.init)  kids.push(n.init);
            if (n.cond)  kids.push(n.cond);
            if (n.update) kids.push(n.update);
            if (n.body?.length) kids.push({ node: 'Block', body: n.body, _tag: 'body' });
            return kids;
        }
        case 'BinaryOp': return [n.left, n.right].filter(Boolean);
        case 'UnaryOp':  return [n.operand].filter(Boolean);
        case 'PostfixOp': return [n.operand].filter(Boolean);
        default: return [];
    }
}

/* JSON AST renderer */
function renderASTNode(node, key) {
    const lbl = key !== null && key !== undefined
        ? `<span class="ast-key">${esc(String(key))}:</span> ` : '';

    if (node === null || node === undefined)
        return `<li><span class="ast-null">${lbl}null</span></li>`;

    if (typeof node !== 'object')
        return `<li><span class="ast-key">${lbl}</span><span class="ast-val">${esc(String(node))}</span></li>`;

    if (Array.isArray(node)) {
        if (!node.length) return `<li><span class="ast-null">${lbl}[ ]</span></li>`;
        const items = node.map(v => renderASTNode(v, null)).join('');
        return `<li>
            <span class="ast-toggle" onclick="toggleAST(this)">
                <span class="ast-caret">▾</span>${lbl}<span style="color:var(--text-3)">[${node.length}]</span>
            </span>
            <ul>${items}</ul>
        </li>`;
    }

    const nodeType = node.node;
    const entries  = Object.entries(node).filter(([k]) => !['line','col'].includes(k));
    const children = entries.map(([k,v]) => renderASTNode(v, k)).join('');
    const cls      = nodeType ? `ast-node an-${nodeType}` : 'ast-node an-generic';
    const label    = nodeType ? `<span>${nodeType}</span>` : '<span>{ }</span>';

    return `<li>
        <span class="${cls} ast-toggle" onclick="toggleAST(this)">
            <span class="ast-caret">${children ? '▾' : '·'}</span>${lbl}${label}
        </span>
        ${children ? `<ul>${children}</ul>` : ''}
    </li>`;
}

function toggleAST(el) {
    el.parentElement.classList.toggle('collapsed');
    const c = el.querySelector('.ast-caret');
    if (c) c.textContent = el.parentElement.classList.contains('collapsed') ? '▸' : '▾';
}

/* ── Phase 3 — Semantic ──────────────────────────────────────────────── */
function renderSemantic(phData) {
    $outputTitle.textContent = '03 — Semantic Analysis';
    setTabs(['Symbol Table', 'Errors'], renderSemanticTab);
    _activeOutTab = 0;
    renderSemanticTab(0, phData);
}

function renderSemanticTab(tabIdx, phData) {
    phData = phData || (_compileData?.phases?.semantic);
    if (!phData) return;

    const symbols = phData.symbols || [];
    const errors  = phData.errors  || [];

    let html = '';

    if (tabIdx === 0) {
        // Symbol table
        if (errors.length) {
            html += `<div class="tag-row"><span class="tag tag-err">✖ ${errors.length} semantic error(s)</span></div>`;
        }
        if (!symbols.length) {
            html += '<div class="empty-msg">No symbols declared.</div>';
            setOutputHTML(html);
            return;
        }

        html += `<div class="tag-row">
            <span class="tag tag-ok">✓ ${symbols.length} symbol(s)</span>
        </div>`;
        html += '<div class="sym-table-wrap"><table class="sym-table"><thead><tr>';
        ['#','Name','Keyword','Type','Value','Scope','Line'].forEach(h => {
            html += `<th>${h}</th>`;
        });
        html += '</tr></thead><tbody>';

        symbols.forEach((s, i) => {
            const tc = { int:'tb-int', float:'tb-float', string:'tb-string',
                         char:'tb-char', bool:'tb-bool', function:'tb-function' }[s.type] || 'tb-unknown';
            html += `<tr>
                <td class="sym-idx">${i+1}</td>
                <td class="sym-name"><span>${esc(s.name)}</span></td>
                <td class="sym-kind"><span>${esc(s.kind)}</span></td>
                <td class="sym-type"><span class="type-badge ${tc}">${esc(s.type)}</span></td>
                <td class="sym-value"><code>${esc(s.value || '—')}</code></td>
                <td class="sym-scope"><span>${esc(s.scope)}</span></td>
                <td class="sym-line">${s.line || '—'}</td>
            </tr>`;
        });

        html += '</tbody></table></div>';
    } else {
        // Errors tab
        if (!errors.length) {
            html += '<div class="empty-msg" style="color:var(--green)">✓ No semantic errors</div>';
        } else {
            html += `<div class="tag-row"><span class="tag tag-err">✖ ${errors.length} error(s)</span></div>`;
            errors.forEach(e => { html += errorBanner(e); });
        }
    }

    setOutputHTML(html);
}

/* ── Phase 4 — IR Generation ─────────────────────────────────────────── */
function renderIR(phData) {
    $outputTitle.textContent = '04 — IR / Three-Address Code';
    setTabs(['TAC']);
    _activeOutTab = 0;

    const instrs = phData.instructions || [];
    let html = '';

    html += `<div class="tag-row">
        <span class="tag tag-ok">✓ ${instrs.length} instructions</span>
    </div>`;
    html += renderTACBlock(instrs);
    setOutputHTML(html);
}

/* ── Phase 5 — Optimization ──────────────────────────────────────────── */
function renderOptimization(phData) {
    $outputTitle.textContent = '05 — Code Optimization';
    setTabs(['Before', 'After', 'Changes & Stats'], renderOptTab);
    _activeOutTab = 0;
    renderOptTab(0, phData);
}

function renderOptTab(tabIdx, phData) {
    phData = phData || (_compileData?.phases?.optimization);
    if (!phData) return;

    const before  = phData.before  || [];
    const after   = phData.after   || [];
    const changes = phData.changes || [];
    const stats   = phData.stats   || {};
    const removed = phData.removed || 0;

    let html = '';

    if (tabIdx === 0) {
        html += `<div class="ph-label">Before Optimization (${before.length} instructions)</div>`;
        html += renderTACBlock(before);
    } else if (tabIdx === 1) {
        html += `<div class="ph-label">After Optimization (${after.length} instructions, ${removed} removed)</div>`;
        html += renderTACBlock(after);
    } else {
        // Stats
        html += '<div class="stats-grid">';
        Object.entries(stats).forEach(([name, count]) => {
            html += `<div class="stat-card">
                <div class="stat-name">${esc(name)}</div>
                <div class="stat-val ${count === 0 ? 'zero' : ''}">${count}</div>
            </div>`;
        });
        html += `<div class="stat-card">
            <div class="stat-name">Instructions Removed</div>
            <div class="stat-val ${removed === 0 ? 'zero' : ''}">${removed}</div>
        </div>`;
        html += '</div>';
        html += '<div class="ph-divider"></div>';
        html += `<div class="ph-label">Change Log (${changes.length} optimization(s) applied)</div>`;
        if (!changes.length) {
            html += '<div class="empty-msg">No optimizations were applicable.</div>';
        } else {
            html += '<ul class="changes-list">';
            changes.forEach(c => {
                html += `<li class="change-item">${esc(c)}</li>`;
            });
            html += '</ul>';
        }
    }

    setOutputHTML(html);
}

/* ── Phase 6 — Code Generation ───────────────────────────────────────── */
function renderCodegen(phData) {
    $outputTitle.textContent = '06 — Assembly Code Generation';
    setTabs(['Assembly', 'Registers'], renderCodegenTab);
    _activeOutTab = 0;
    renderCodegenTab(0, phData);
}

function renderCodegenTab(tabIdx, phData) {
    phData = phData || (_compileData?.phases?.codegen);
    if (!phData) return;

    const asmLines  = phData.assembly    || [];
    const regMap    = phData.register_map || {};
    let html = '';

    if (tabIdx === 0) {
        html += `<div class="tag-row">
            <span class="tag tag-ok">✓ ${asmLines.length} instructions</span>
            <span class="tag tag-info">Registers: R0–R7, RET</span>
        </div>`;
        html += renderASMBlock(asmLines);
    } else {
        // Register map
        const entries = Object.entries(regMap);
        if (!entries.length) {
            html += '<div class="empty-msg">No register assignments.</div>';
        } else {
            html += '<div class="ph-label">Register Allocation Map</div>';
            html += '<div class="reg-table">';
            entries.forEach(([reg, variable]) => {
                html += `<div class="reg-card">
                    <span class="reg-name">${esc(reg)}</span>
                    <span class="reg-arrow">→</span>
                    <span class="reg-var">${esc(variable)}</span>
                </div>`;
            });
            html += '</div>';
        }
    }

    setOutputHTML(html);
}

/* ════════════════════════ CODE BLOCK RENDERERS ══════════════════════════ */
function renderTACBlock(instrs) {
    if (!instrs.length) return '<div class="empty-msg">No instructions.</div>';
    let html = '<div class="code-block"><table style="border-collapse:collapse;width:100%;padding:0.5rem 0">';
    instrs.forEach((instr, i) => {
        const text = (instr.text || '').replace(/\n/g, '');
        const isLabel  = instr.op === 'label';
        const isFunc   = instr.op === 'func_begin';
        const isEndF   = instr.op === 'func_end';
        const isComment= text.trim().startsWith(';');
        let cls = '';
        if (isLabel)   cls = 'is-label';
        if (isFunc)    cls = 'is-func';
        if (isEndF)    cls = 'is-endfunc';
        if (isComment) cls = 'is-comment';
        html += `<tr class="code-line ${cls}">
            <td class="code-lnum">${i+1}</td>
            <td class="code-text">${tacHighlight(text)}</td>
        </tr>`;
    });
    html += '</table></div>';
    return html;
}

function renderASMBlock(lines) {
    if (!lines.length) return '<div class="empty-msg">No assembly generated.</div>';
    let html = '<div class="code-block"><table style="border-collapse:collapse;width:100%;padding:0.5rem 0">';
    lines.forEach((line, i) => {
        const isComment = line.trim().startsWith(';');
        const isLabel   = !isComment && !line.startsWith(' ') && !line.startsWith('\t') && line.includes(':');
        const isFunc    = line.trim().startsWith('FUNCTION');
        const isEndF    = line.trim().startsWith('END_FUNCTION');
        let cls = '';
        if (isLabel)   cls = 'is-label';
        if (isComment) cls = 'is-comment';
        if (isFunc || isEndF) cls = 'is-func';
        html += `<tr class="code-line ${cls}">
            <td class="code-lnum">${i+1}</td>
            <td class="code-text">${asmHighlight(line)}</td>
        </tr>`;
    });
    html += '</table></div>';
    return html;
}

/* ════════════════════════ SYNTAX HIGHLIGHTING ═══════════════════════════ */
const TAC_KW = ['if_false','if_true','goto','call','param','return','print','read','func','endfunc'];
const ASM_OPS = ['MOV','LOAD','STORE','ADD','SUB','MUL','DIV','MOD','NEG','NOT','CMP',
                  'JMP','JE','JNE','JG','JL','JGE','JLE','PUSH','POP','CALL','RET',
                  'PRINT','READ','SETE','SETNE','SETG','SETL','SETGE','SETLE','AND','OR','NOP'];

function tacHighlight(text) {
    if (!text) return '';
    let s = esc(text);
    TAC_KW.forEach(kw => {
        s = s.replace(new RegExp(`\\b${kw}\\b`, 'g'),
            `<span class="kw">${kw}</span>`);
    });
    // temps t1 t2 …
    s = s.replace(/\b(t\d+)\b/g, '<span class="tmp">$1</span>');
    // labels L1:
    s = s.replace(/\b(L\d+)\b/g, '<span class="lbl">$1</span>');
    // numbers
    s = s.replace(/\b(\d+\.?\d*)\b/g, '<span class="num">$1</span>');
    // strings "…"
    s = s.replace(/(&quot;[^&]*&quot;)/g, '<span class="str">$1</span>');
    // comments
    s = s.replace(/(;.*)$/, '<span class="asm-com">$1</span>');
    return s;
}

function asmHighlight(text) {
    if (!text) return '';
    let s = esc(text);
    // Comments
    s = s.replace(/(;.*)$/, '<span class="asm-com">$1</span>');
    // Opcodes
    ASM_OPS.forEach(op => {
        s = s.replace(new RegExp(`\\b(${op})\\b`),
            '<span class="asm-op">$1</span>');
    });
    // Registers R0-R7, RET, BP, SP
    s = s.replace(/\b(R[0-7]|RET|BP|SP)\b/g, '<span class="asm-reg">$1</span>');
    // Numbers
    s = s.replace(/\b(\d+)\b/g, '<span class="num">$1</span>');
    // Strings
    s = s.replace(/(&quot;[^&]*&quot;)/g, '<span class="str">$1</span>');
    return s;
}

/* ═════════════════════════ UI HELPERS ═══════════════════════════════════ */
function setOutputHTML(html) {
    $outputBody.innerHTML = html;
}

function showSplash() {
    $outputBody.innerHTML = `<div class="splash">
        <div class="splash-icon">
            <svg viewBox="0 0 64 64" fill="none">
                <circle cx="32" cy="32" r="30" stroke="var(--primary)" stroke-width="1.5" stroke-dasharray="4 3" opacity="0.4"/>
                <polygon points="22,16 48,32 22,48" fill="var(--primary)" opacity="0.8"/>
            </svg>
        </div>
        <p class="splash-title">NovaLang Compiler Ready</p>
        <p class="splash-sub">Write code and click <strong>Compile All</strong> to run the pipeline.</p>
        <div class="splash-pipeline">
            <span>Lexical</span><span class="sp-arrow">›</span>
            <span>Syntax</span><span class="sp-arrow">›</span>
            <span>Semantic</span><span class="sp-arrow">›</span>
            <span>IR</span><span class="sp-arrow">›</span>
            <span>Optimize</span><span class="sp-arrow">›</span>
            <span>CodeGen</span>
        </div>
    </div>`;
    $outputTabs.innerHTML = '';
    $outputTitle.textContent = 'Pipeline Output';
}

function showOutputError(msg) {
    setOutputHTML(`<div class="error-banner">${esc(msg)}</div>`);
}

function errorBanner(msg) {
    return `<div class="error-banner">${esc(msg)}</div>`;
}

function setTabs(labels, onTab) {
    $outputTabs.innerHTML = '';
    labels.forEach((lbl, i) => {
        const btn = document.createElement('button');
        btn.className = 'out-tab' + (i === 0 ? ' active' : '');
        btn.textContent = lbl;
        btn.addEventListener('click', () => {
            $outputTabs.querySelectorAll('.out-tab').forEach((b,j) => {
                b.classList.toggle('active', j === i);
            });
            _activeOutTab = i;
            if (onTab) onTab(i);
        });
        $outputTabs.appendChild(btn);
    });
}

function setStatus(type, text) {
    $statusLed.className = 'status-led ' + type;
    $engineDot.className = 'status-dot ' + type;
    $statusPhase.textContent = text;
}

function showProgress(visible) {
    $progressOverlay.classList.toggle('visible', visible);
    if (visible) {
        $progressBar.style.width = '0%';
        $progressPhase.textContent = 'Starting…';
    }
}

function setProgressPhase(label, pct) {
    $progressPhase.textContent = label;
    $progressBar.style.width = pct + '%';
}

function sleep(ms) { return new Promise(r => setTimeout(r, ms)); }

function esc(str) {
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

/* ── Pipeline node state ─────────────────────────────────────────────── */
function getPipeNode(phase) {
    return document.querySelector(`.pipe-node[data-phase="${phase}"]`);
}
function getSideBtn(phase) {
    return document.querySelector(`.phase-btn[data-phase="${phase}"]`);
}

function setPipeRunning(phase) {
    const n = getPipeNode(phase);
    if (n) { n.className = 'pipe-node running'; }
}
function setPipeDone(phase) {
    const n = getPipeNode(phase);
    if (n) n.className = 'pipe-node done';
}
function setPipeError(phase) {
    const n = getPipeNode(phase);
    if (n) n.className = 'pipe-node error';
}

function resetBadges() {
    document.querySelectorAll('.phase-badge').forEach(b => { b.textContent = ''; b.className = 'phase-badge'; });
    document.querySelectorAll('.pipe-node').forEach(n => {
        n.classList.remove('done', 'error', 'running');
    });
}

function setBadge(phase, phData) {
    const el = document.getElementById('badge-' + phase);
    if (!el) return;
    const count = phData.count ?? phData.instructions?.length ?? phData.tokens?.length;
    if (count !== undefined) {
        el.textContent = count;
        el.className = 'phase-badge num';
    } else {
        el.textContent = '✓';
        el.className = 'phase-badge ok';
    }
}

function setBadgeError(phase, phData) {
    const el = document.getElementById('badge-' + phase);
    if (!el) return;
    const ec = phData.errors?.length || 0;
    el.textContent = ec + ' err';
    el.className = 'phase-badge err';
}

/* ── Pane resizer ────────────────────────────────────────────────────── */
function initResizer() {
    const resizer = document.getElementById('resizer');
    const edPane  = document.getElementById('editorPane');
    const outPane = document.getElementById('outputPane');
    const layout  = document.getElementById('editorLayout');
    if (!resizer || !edPane || !outPane) return;

    let dragging = false, startX = 0, startW = 0;

    resizer.addEventListener('mousedown', e => {
        dragging = true;
        startX   = e.clientX;
        startW   = edPane.getBoundingClientRect().width;
        resizer.classList.add('dragging');
        document.body.style.cursor     = 'col-resize';
        document.body.style.userSelect = 'none';
        e.preventDefault();
    });

    document.addEventListener('mousemove', e => {
        if (!dragging) return;
        const total  = layout.getBoundingClientRect().width - resizer.offsetWidth - 20;
        const minW   = Math.max(180, total * 0.15);
        const maxW   = total * 0.85;
        const newEdW = Math.min(Math.max(startW + (e.clientX - startX), minW), maxW);
        edPane.style.flex  = `0 0 ${newEdW}px`;
        outPane.style.flex = `0 0 ${total - newEdW}px`;
    });

    document.addEventListener('mouseup', () => {
        if (!dragging) return;
        dragging = false;
        resizer.classList.remove('dragging');
        document.body.style.cursor     = '';
        document.body.style.userSelect = '';
    });
}
