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
let _parserType   = 'SLR1'; // LR0 | SLR1 | LALR1 | CLR1
let _treeType     = 'simple';
let _vizData      = null;   // cached /parse-viz result
let _vizCode      = '';     // code used for _vizData
let _vizMode      = '';     // mode used for _vizData
let _traceStep    = 0;      // current parse trace step
let _traceTimer   = null;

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
        _vizData = null; _vizCode = ''; _vizMode = '';
        showSplash();
        resetBadges();
    });

    // Parser / Tree controls (live in the Syntax panel, not the toolbar)
    document.getElementById('parserType').addEventListener('change', e => {
        _parserType = e.target.value;
        _vizData = null;
        if (_compileData && _activePhase === 'syntax') renderSyntax(_compileData.phases.syntax);
    });
    document.getElementById('treeType').addEventListener('change', e => {
        _treeType = e.target.value;
        if (_compileData && _activePhase === 'syntax') renderSyntax(_compileData.phases.syntax);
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

    // Show parser/tree controls only in Syntax phase
    const syntaxCtrl = document.getElementById('syntaxControls');
    if (syntaxCtrl) syntaxCtrl.style.display = (phase === 'syntax') ? 'flex' : 'none';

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
    const tabs = ['Parse Tree', 'AST (JSON)', 'Grammar', 'FIRST / FOLLOW',
                  'Item Sets / DFA', 'Action Table', 'GOTO Table', 'Parse Trace'];
    setTabs(tabs, renderSyntaxTab);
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

    // Tabs 0-1 use only the AST (no parse-viz needed)
    if (tabIdx === 0) {
        if (!ast) { html += '<div class="empty-msg">No AST.</div>'; setOutputHTML(html); return; }
        const treeLabel = {simple:'Simple Parse Tree', annotated:'Annotated Parse Tree', ast:'AST View'}[_treeType] || 'Parse Tree';
        html += `<div class="tag-row">
            <span class="tag tag-ok">✓ AST built</span>
            <span class="tag tag-info">${treeLabel}</span>
            <span class="tag tag-mode">${_parserType}</span>
        </div>`;
        const semData = _compileData?.phases?.semantic || {};
        if (_treeType === 'simple') {
            html += buildSimpleParseTree(ast);
        } else if (_treeType === 'annotated') {
            html += buildAnnotatedParseTree(ast, semData);
        } else {
            html += buildVisualTree(ast);
        }
        setOutputHTML(html); return;
    }
    if (tabIdx === 1) {
        if (!ast) { html += '<div class="empty-msg">No AST.</div>'; setOutputHTML(html); return; }
        html += `<div class="tag-row"><span class="tag tag-ok">✓ AST built</span></div>`;
        html += `<ul class="ast-json">${renderASTNode(ast, null)}</ul>`;
        setOutputHTML(html); return;
    }

    // Tabs 2–7 need parser visualization data
    fetchVizAndRender(tabIdx, phData);
}

async function fetchVizAndRender(tabIdx, phData) {
    const code = $codeInput.value.trim();
    if (!code) {
        setOutputHTML('<div class="empty-msg">Write code first, then compile.</div>'); return;
    }
    if (_vizData && _vizCode === code && _vizMode === _parserType) {
        renderVizTab(tabIdx, _vizData);
        return;
    }
    setOutputHTML(`<div class="empty-msg viz-loading">
        <div class="spin"></div>
        Building ${_parserType} tables…</div>`);
    try {
        const resp = await fetch('/parse-viz', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({code, parser_type: _parserType}),
        });
        const data = await resp.json();
        if (!data.success && data.error) {
            setOutputHTML(errorBanner(data.error)); return;
        }
        _vizData = data; _vizCode = code; _vizMode = _parserType;
        renderVizTab(tabIdx, _vizData);
    } catch(e) {
        setOutputHTML(errorBanner('Parser visualization error: ' + e.message));
    }
}

function renderVizTab(tabIdx, viz) {
    if (!viz) return;
    switch(tabIdx) {
        case 2: renderGrammar(viz);       break;
        case 3: renderFirstFollow(viz);   break;
        case 4: renderItemSets(viz);      break;
        case 5: renderActionTable(viz);   break;
        case 6: renderGotoTable(viz);     break;
        case 7: renderParseTrace(viz);    break;
    }
}

/* Visual AST tree (AST View mode — shows compact AST with values) */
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
    setTabs(['Annotated Parse Tree', 'SDD Evaluation',
             'Type Checking', 'Scope Analysis', 'Errors'], renderSemanticTab);
    _activeOutTab = 0;
    renderSemanticTab(0, phData);
}

function renderSemanticTab(tabIdx, phData) {
    phData = phData || (_compileData?.phases?.semantic);
    if (!phData) return;
    const symbols       = phData.symbols       || [];
    const errors        = phData.errors        || [];
    const sdd           = phData.sdd           || [];
    const grammarRules  = phData.grammar_rules || [];
    const type_checks   = phData.type_checks   || [];
    const scopes        = phData.scopes        || [];
    let html = '';

    if (tabIdx === 0) {
        // Annotated Parse Tree — tree structure + semantic attributes
        const ast = _compileData?.phases?.syntax?.ast;
        if (!ast) {
            html += '<div class="empty-msg">No AST available.</div>';
            setOutputHTML(html); return;
        }
        if (errors.length)
            html += `<div class="tag-row"><span class="tag tag-err">✖ ${errors.length} semantic error(s)</span></div>`;
        html += `<div class="tag-row">
            <span class="tag tag-ok">Annotated Parse Tree</span>
            <span class="tag tag-info">${symbols.length} symbol(s) annotated</span>
            <span class="tag tag-mode">Phase 3 — Semantic</span>
        </div>`;
        html += buildAnnotatedParseTree(ast, phData);

    } else if (tabIdx === 1) {
        // SDD Evaluation — Grammar productions + semantic rules + attribute evaluations
        html += `<div class="tag-row">
            <span class="tag tag-ok">Syntax-Directed Definitions</span>
            <span class="tag tag-info">${grammarRules.length} grammar productions</span>
            <span class="tag tag-info">${sdd.length} attribute evaluations</span>
        </div>`;

        // ── Section 1: Grammar + SDD Rules (static) ──────────────────────────
        html += `<div class="sdd-section-head">
            <div class="sdd-sec-title">NovaLang Grammar with Semantic Rules</div>
            <div class="sdd-sec-sub">TAC Translation Scheme — attribute equations for each grammar production</div>
        </div>`;
        html += '<div class="sym-table-wrap"><table class="sym-table sdd-grammar-table"><thead><tr>';
        ['Production', 'Attribute', 'Kind', 'Semantic Rule / Equation'].forEach(h => {
            html += `<th>${h}</th>`;
        });
        html += '</tr></thead><tbody>';
        grammarRules.forEach(prod => {
            html += `<tr class="sdd-prod-header">
                <td colspan="4" class="sdd-prod-cell">
                    <span class="sdd-prod-idx">${prod.prod_idx}</span>
                    <code class="sdd-prod-text">${esc(prod.production)}</code>
                </td>
            </tr>`;
            (prod.rules || []).forEach(rule => {
                const kc = rule.kind === 'synthesized' ? 'sdd-synth' :
                           rule.kind === 'inherited'   ? 'sdd-inh'   : 'sdd-term';
                html += `<tr class="sdd-rule-row">
                    <td></td>
                    <td class="sdd-attr">${esc(rule.attribute)}</td>
                    <td><span class="sdd-kind ${kc}">${esc(rule.kind)}</span></td>
                    <td class="sdd-equation">${esc(rule.equation)}</td>
                </tr>`;
            });
        });
        html += '</tbody></table></div>';

        // ── Section 2: Attribute Evaluation for Current Input (dynamic) ───────
        html += `<div class="sdd-section-head sdd-section-eval">
            <div class="sdd-sec-title">Attribute Evaluation for Current Program</div>
            <div class="sdd-sec-sub">Values computed bottom-up (synthesized) and top-down (inherited) during semantic analysis</div>
        </div>`;
        if (!sdd.length) {
            html += '<div class="empty-msg">No attribute evaluations for this program.</div>';
        } else {
            html += '<div class="sym-table-wrap"><table class="sym-table sdd-table"><thead><tr>';
            ['#', 'Production Used', 'Attribute', 'Evaluated Value', 'Kind', 'Semantic Rule'].forEach(h => {
                html += `<th>${h}</th>`;
            });
            html += '</tr></thead><tbody>';
            sdd.forEach((row, i) => {
                const kc = row.kind === 'synthesized' ? 'sdd-synth' :
                           row.kind === 'inherited'   ? 'sdd-inh'   : 'sdd-term';
                html += `<tr>
                    <td class="sym-idx">${i+1}</td>
                    <td class="sdd-prod">${esc(row.production)}</td>
                    <td class="sdd-attr">${esc(row.attribute)}</td>
                    <td class="sdd-val"><code>${esc(row.value)}</code></td>
                    <td><span class="sdd-kind ${kc}">${esc(row.kind)}</span></td>
                    <td class="sdd-rule">${esc(row.rule)}</td>
                </tr>`;
            });
            html += '</tbody></table></div>';
        }

    } else if (tabIdx === 2) {
        // Type Checking
        html += `<div class="tag-row"><span class="tag tag-ok">Type Checking Analysis</span>
                 <span class="tag tag-info">${type_checks.length} checks</span></div>`;
        if (!type_checks.length) { html += '<div class="empty-msg">No type checks.</div>'; setOutputHTML(html); return; }
        html += '<div class="sym-table-wrap"><table class="sym-table"><thead><tr>';
        ['#','Expression','Expected Type','Actual Type','Status','Note'].forEach(h => { html += `<th>${h}</th>`; });
        html += '</tr></thead><tbody>';
        type_checks.forEach((tc, i) => {
            const sc = tc.status === 'ok' ? 'tc-ok' : tc.status === 'warning' ? 'tc-warn' : 'tc-err';
            const si = tc.status === 'ok' ? '✓' : tc.status === 'warning' ? '⚠' : '✖';
            html += `<tr class="${sc}-row">
                <td class="sym-idx">${i+1}</td>
                <td><code>${esc(tc.expr)}</code></td>
                <td><span class="type-badge">${esc(tc.expected)}</span></td>
                <td><span class="type-badge">${esc(tc.actual)}</span></td>
                <td><span class="tc-status ${sc}">${si}</span></td>
                <td class="sym-value">${esc(tc.note)}</td>
            </tr>`;
        });
        html += '</tbody></table></div>';

    } else if (tabIdx === 3) {
        // Scope Analysis
        html += `<div class="tag-row"><span class="tag tag-ok">Scope Analysis</span>
                 <span class="tag tag-info">${scopes.length} scope(s)</span></div>`;
        scopes.forEach(sc => {
            html += `<div class="scope-block">
                <div class="scope-header">
                    <span class="scope-name">${esc(sc.name)}</span>
                    <span class="scope-count">${sc.variables.length} variable(s)</span>
                </div>`;
            if (sc.variables.length) {
                html += '<table class="sym-table scope-vars"><thead><tr>';
                ['Name','Type','Kind','Value','Line'].forEach(h => { html += `<th>${h}</th>`; });
                html += '</tr></thead><tbody>';
                sc.variables.forEach(v => {
                    const tc2 = {integer:'tb-int',float:'tb-float',string:'tb-string',
                                 char:'tb-char',boolean:'tb-bool',function:'tb-function'}[v.type] || 'tb-unknown';
                    html += `<tr>
                        <td class="sym-name"><span>${esc(v.name)}</span></td>
                        <td><span class="type-badge ${tc2}">${esc(v.type)}</span></td>
                        <td><span>${esc(v.kind)}</span></td>
                        <td><code>${esc(v.value)}</code></td>
                        <td>${v.line}</td>
                    </tr>`;
                });
                html += '</tbody></table>';
            }
            html += '</div>';
        });

    } else {
        // Errors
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
    setTabs([
        'Optimization Report',
        'Side-by-Side View',
        'Leaders',
        'Basic Blocks',
        'Flow Graph',
        'Change Log',
    ], renderOptTab);
    _activeOutTab = 0;
    renderOptTab(0, phData);
}

function renderOptTab(tabIdx, phData) {
    phData = phData || (_compileData?.phases?.optimization);
    if (!phData) return;

    const before   = phData.before   || [];
    const after    = phData.after    || [];
    const changes  = phData.changes  || [];
    const stats    = phData.stats    || {};
    const applied  = phData.applied_optimizations || [];
    const removed  = phData.removed  || 0;
    const bCount   = phData.before_count ?? before.length;
    const aCount   = phData.after_count  ?? after.length;
    const redPct   = phData.reduction_pct ?? (bCount ? Math.round((removed/bCount)*1000)/10 : 0);

    let html = '';

    /* ── Tab 0: Optimization Report ─────────────────────────────────── */
    if (tabIdx === 0) {
        html += `<div class="opt-report">`;

        // Summary banner
        html += `<div class="opt-banner">
            <div class="opt-stat-big">
                <div class="opt-stat-val">${bCount}</div>
                <div class="opt-stat-lbl">Original Instructions</div>
            </div>
            <div class="opt-arrow-big">&#8594;</div>
            <div class="opt-stat-big opt-stat-after">
                <div class="opt-stat-val">${aCount}</div>
                <div class="opt-stat-lbl">Optimized Instructions</div>
            </div>
            <div class="opt-divider-v"></div>
            <div class="opt-stat-big opt-stat-red">
                <div class="opt-stat-val">${removed}</div>
                <div class="opt-stat-lbl">Instructions Reduced</div>
            </div>
            <div class="opt-stat-big opt-stat-pct">
                <div class="opt-stat-val">${redPct}%</div>
                <div class="opt-stat-lbl">Optimization Ratio</div>
            </div>
        </div>`;

        // Per-pass stat cards
        html += `<div class="opt-section-title">Pass Statistics</div>`;
        html += `<div class="opt-stats-grid">`;
        Object.entries(stats).forEach(([name, count]) => {
            const active = count > 0;
            html += `<div class="opt-stat-card ${active ? 'opt-card-active' : 'opt-card-zero'}">
                <div class="opt-card-icon">${active ? '&#10003;' : '&#8212;'}</div>
                <div class="opt-card-body">
                    <div class="opt-card-name">${esc(name)}</div>
                    <div class="opt-card-count">${count} change${count !== 1 ? 's' : ''}</div>
                </div>
            </div>`;
        });
        html += `</div>`;

        // Applied optimizations checklist
        html += `<div class="opt-section-title">Applied Optimizations</div>`;
        if (!applied.length) {
            html += `<div class="opt-none-msg">No optimizations applicable to this code.</div>`;
        } else {
            html += `<div class="opt-applied-list">`;
            const allPasses = Object.keys(stats);
            allPasses.forEach(name => {
                const isApplied = applied.includes(name);
                html += `<div class="opt-applied-item ${isApplied ? 'opt-applied-yes' : 'opt-applied-no'}">
                    <span class="opt-check">${isApplied ? '&#10003;' : '&#9675;'}</span>
                    <span class="opt-pass-name">${esc(name)}</span>
                </div>`;
            });
            html += `</div>`;
        }

        html += `</div>`; // /opt-report
    }

    /* ── Tab 1: Side-by-Side View ───────────────────────────────────── */
    else if (tabIdx === 1) {
        // Build sets for diff highlighting
        const beforeTexts = before.map(i => (i.text || '').trim());
        const afterTexts  = after.map(i  => (i.text || '').trim());
        const afterSet    = new Set(afterTexts);
        const beforeSet   = new Set(beforeTexts);

        html += `<div class="opt-compare-header">
            <div class="opt-compare-badge opt-badge-before">
                <span class="opt-badge-icon">&#128196;</span>
                Original IR &nbsp;<span class="opt-badge-count">${bCount} instructions</span>
            </div>
            <div class="opt-compare-badge opt-badge-after">
                <span class="opt-badge-icon">&#9889;</span>
                Optimized IR &nbsp;<span class="opt-badge-count">${aCount} instructions &bull; ${removed} removed</span>
            </div>
        </div>`;

        html += `<div class="opt-side-by-side">`;

        // BEFORE column
        html += `<div class="opt-col opt-col-before">
            <div class="opt-col-head">Original Intermediate Code</div>
            <div class="code-block opt-code">
            <table style="border-collapse:collapse;width:100%">`;
        before.forEach((instr, i) => {
            const txt = (instr.text || '').replace(/\n/g, '').trim();
            const removed_line = !afterSet.has(txt);
            const cls = removed_line ? 'opt-line-removed' : '';
            html += `<tr class="code-line ${cls}">
                <td class="code-lnum">${i+1}</td>
                <td class="code-text">${tacHighlight(txt)}${removed_line ? '<span class="opt-del-tag">removed</span>' : ''}</td>
            </tr>`;
        });
        html += `</table></div></div>`;

        // AFTER column
        html += `<div class="opt-col opt-col-after">
            <div class="opt-col-head">Optimized Intermediate Code</div>
            <div class="code-block opt-code">
            <table style="border-collapse:collapse;width:100%">`;
        after.forEach((instr, i) => {
            const txt = (instr.text || '').replace(/\n/g, '').trim();
            const is_new = !beforeSet.has(txt);
            const cls = is_new ? 'opt-line-new' : '';
            html += `<tr class="code-line ${cls}">
                <td class="code-lnum">${i+1}</td>
                <td class="code-text">${tacHighlight(txt)}${is_new ? '<span class="opt-new-tag">optimized</span>' : ''}</td>
            </tr>`;
        });
        html += `</table></div></div>`;

        html += `</div>`; // /opt-side-by-side

        html += `<div class="opt-compare-footer">
            <span class="opt-cf-before">Lines Before: <strong>${bCount}</strong></span>
            <span class="opt-cf-sep">|</span>
            <span class="opt-cf-after">Lines After: <strong>${aCount}</strong></span>
            <span class="opt-cf-sep">|</span>
            <span class="opt-cf-pct">Reduction: <strong>${redPct}%</strong></span>
        </div>`;
    }

    /* ── Tab 2: Leaders ─────────────────────────────────────────────── */
    else if (tabIdx === 2) {
        const cfg     = phData.cfg || {};
        const leaders = cfg.leaders || [];
        if (!leaders.length) {
            html += '<div class="empty-msg">No leaders computed (empty IR).</div>';
        } else {
            html += `<div class="tag-row">
                <span class="tag tag-ok">&#10003; ${leaders.length} leader(s) identified</span>
                <span class="tag tag-info">Rules: First · Jump Target · Follows Branch</span>
            </div>`;
            html += `<div class="opt-section-title">Leader Identification Rules</div>
            <div class="leader-rules">
                <div class="ldr-rule"><span class="ldr-rule-num">Rule 1</span>The first instruction of the program is always a leader.</div>
                <div class="ldr-rule"><span class="ldr-rule-num">Rule 2</span>Any instruction that is the target of a conditional or unconditional jump is a leader.</div>
                <div class="ldr-rule"><span class="ldr-rule-num">Rule 3</span>Any instruction that immediately follows a conditional jump, return, or function boundary is a leader.</div>
            </div>`;
            html += `<div class="opt-section-title" style="margin-top:1rem">Identified Leaders</div>`;
            html += `<div class="sym-table-wrap"><table class="sym-table leader-table"><thead><tr>
                <th>#</th><th>Line</th><th>Instruction</th><th>Block</th><th>Reason</th>
            </tr></thead><tbody>`;
            leaders.forEach((ldr, i) => {
                html += `<tr>
                    <td class="sym-idx">${i + 1}</td>
                    <td class="ldr-line">${ldr.line}</td>
                    <td class="ldr-instr"><code>${esc(ldr.text || '(empty)')}</code></td>
                    <td><span class="blk-badge">B${i}</span></td>
                    <td class="ldr-reason">${esc(ldr.reason)}</td>
                </tr>`;
            });
            html += '</tbody></table></div>';
        }
    }

    /* ── Tab 3: Basic Blocks ─────────────────────────────────────────── */
    else if (tabIdx === 3) {
        const cfg    = phData.cfg || {};
        const blocks = cfg.blocks || [];
        const edges  = cfg.edges  || [];
        if (!blocks.length) {
            html += '<div class="empty-msg">No basic blocks computed (empty IR).</div>';
        } else {
            html += `<div class="tag-row">
                <span class="tag tag-ok">&#10003; ${blocks.length} basic block(s)</span>
                <span class="tag tag-info">${edges.length} control-flow edge(s)</span>
                <span class="tag tag-mode">Optimized IR</span>
            </div>`;
            html += `<div class="bb-stack">`;
            blocks.forEach((b, bi) => {
                const isEntry = !b.predecessors.length;
                const isExit  = !b.successors.length;
                const cardCls = isEntry ? 'bb2-entry' : isExit ? 'bb2-exit' : '';

                // Build predecessor chips
                const predHtml = b.predecessors.length
                    ? b.predecessors.map(p =>
                        `<span class="bb2-chip bb2-chip-pred">${esc(p)}</span>`).join('')
                    : `<span class="bb2-chip bb2-chip-none">none</span>`;

                // Build successor chips — colour by edge type
                const succEdges = edges.filter(e => e.from === b.id);
                const succHtml  = b.successors.length
                    ? b.successors.map(s => {
                        const edge = succEdges.find(e => e.to === s);
                        const ec   = edge?.type === 'fall-through'     ? 'bb2-chip-fall'
                                   : edge?.type === 'conditional-true'  ? 'bb2-chip-cond'
                                   :                                       'bb2-chip-jump';
                        return `<span class="bb2-chip ${ec}">${esc(s)}</span>`;
                    }).join('')
                    : `<span class="bb2-chip bb2-chip-none">none</span>`;

                html += `<div class="bb2-card ${cardCls}">
                    <div class="bb2-hdr">
                        <div class="bb2-hdr-left">
                            <span class="bb2-id">${esc(b.id)}</span>
                            ${isEntry ? `<span class="bb2-badge bb2-badge-entry">ENTRY</span>`
                            : isExit  ? `<span class="bb2-badge bb2-badge-exit">EXIT</span>`
                            : `<span class="bb2-badge bb2-badge-mid">BLOCK</span>`}
                        </div>
                        <span class="bb2-range">IR lines&nbsp;${b.start + 1}–${b.end + 1}
                            &nbsp;·&nbsp;${b.instructions.length} instr</span>
                    </div>
                    <div class="bb2-body">`;

                b.instructions.forEach((ln, j) => {
                    const op = b.ops[j] || '';
                    const lc = op === 'label'                             ? 'bb2-op-label'
                             : op === 'if_false' || op === 'if_true'      ? 'bb2-op-branch'
                             : op === 'jump'                              ? 'bb2-op-jump'
                             : op === 'print'                             ? 'bb2-op-io'
                             : op === 'return'                            ? 'bb2-op-return'
                             : op === 'func_begin' || op === 'func_end'   ? 'bb2-op-func'
                             : 'bb2-op-assign';
                    html += `<div class="bb2-instr ${lc}">
                        <span class="bb2-lno">${b.start + j + 1}</span>
                        <code>${esc(ln || '(empty)')}</code>
                    </div>`;
                });

                html += `</div>
                    <div class="bb2-ftr">
                        <div class="bb2-ftr-group">
                            <span class="bb2-ftr-lbl">&#8592; from</span>
                            ${predHtml}
                        </div>
                        <div class="bb2-ftr-group bb2-ftr-right">
                            <span class="bb2-ftr-lbl">to &#8594;</span>
                            ${succHtml}
                        </div>
                    </div>
                </div>`;

                if (bi < blocks.length - 1)
                    html += `<div class="bb2-connector">&#8595;</div>`;
            });
            html += `</div>`;
        }
    }

    /* ── Tab 4: Flow Graph ───────────────────────────────────────────── */
    else if (tabIdx === 4) {
        const cfg    = phData.cfg || {};
        const blocks = cfg.blocks || [];
        const edges  = cfg.edges  || [];
        if (!blocks.length) {
            html += '<div class="empty-msg">No flow graph (empty IR).</div>';
        } else {
            html += `<div class="tag-row">
                <span class="tag tag-ok">Program Flow Graph</span>
                <span class="tag tag-info">${blocks.length} nodes · ${edges.length} edges</span>
            </div>`;
            html += `<div class="cfg-legend">
                <span class="cfg-leg-item"><span class="cfg-leg-dot" style="background:#00e5b4"></span>Fall-through</span>
                <span class="cfg-leg-item"><span class="cfg-leg-dot" style="background:#fb923c"></span>Conditional</span>
                <span class="cfg-leg-item"><span class="cfg-leg-dot" style="background:#a78bfa"></span>Unconditional jump</span>
                <span class="cfg-leg-item"><span class="cfg-leg-dot" style="background:#00e5b4;border:2px solid #00e5b4"></span>Entry</span>
                <span class="cfg-leg-item"><span class="cfg-leg-dot" style="background:#f87171;border:2px solid #f87171"></span>Exit</span>
            </div>`;
            html += renderFlowGraph(blocks, edges);
        }
    }

    /* ── Tab 5: Change Log ───────────────────────────────────────────── */
    else {
        if (!changes.length) {
            html += '<div class="empty-msg">No optimizations were applicable to this code.</div>';
        } else {
            html += `<div class="opt-section-title">Change Log &mdash; ${changes.length} optimization(s) applied</div>`;
            const groups = {};
            changes.forEach(c => {
                const colon = c.indexOf(':');
                const pass  = colon > 0 ? c.slice(0, colon) : 'General';
                if (!groups[pass]) groups[pass] = [];
                groups[pass].push(c.slice(colon + 1).trim());
            });
            Object.entries(groups).forEach(([pass, items]) => {
                html += `<div class="opt-log-group">
                    <div class="opt-log-head">
                        <span class="opt-log-check">&#10003;</span>
                        ${esc(pass)} <span class="opt-log-cnt">(${items.length})</span>
                    </div>
                    <ul class="opt-log-list">`;
                items.forEach(item => {
                    html += `<li class="opt-log-item">${esc(item)}</li>`;
                });
                html += `</ul></div>`;
            });
        }
    }

    setOutputHTML(html);
}

/* ── SVG Program Flow Graph renderer ─────────────────────────────────── */
function renderFlowGraph(blocks, edges) {
    const BLK_W  = 310;
    const HDR_H  = 34;
    const LINE_H = 20;
    const PAD_V  = 10;
    const GAP_V  = 60;
    const CX     = 260;   // horizontal center

    const heights = blocks.map(b => HDR_H + b.instructions.length * LINE_H + PAD_V * 2);
    const tops = [];
    let yy = 24;
    heights.forEach(h => { tops.push(yy); yy += h + GAP_V; });
    const totalH = yy + 10;
    const totalW = CX * 2 + 10;
    const BLK_X  = CX - BLK_W / 2;

    const bidToIdx = {};
    blocks.forEach((b, i) => { bidToIdx[b.id] = i; });

    const COLORS = {
        'fall-through':     '#00e5b4',
        'unconditional':    '#a78bfa',
        'conditional-true': '#fb923c',
    };

    // Marker defs (one per color)
    const markerDefs = Object.entries(COLORS).map(([type, color]) => {
        const mid = `m-${type}`;
        return `<marker id="${mid}" markerWidth="9" markerHeight="7" refX="7" refY="3.5" orient="auto">
            <polygon points="0 0,9 3.5,0 7" fill="${color}"/>
        </marker>`;
    }).join('');

    // Count fwd/back edge lanes to avoid overlap
    let fwdLane = 0, bkLane = 0;

    const edgeSvg = edges.map(e => {
        const si = bidToIdx[e.from];
        const ti = bidToIdx[e.to];
        if (si === undefined || ti === undefined) return '';
        const color = COLORS[e.type] || '#64748b';
        const mid   = `m-${e.type}`;
        const isSeqFall = (e.type === 'fall-through' && ti === si + 1);

        let pathD = '';
        let labelX = 0, labelY = 0, labelAnchor = 'middle';

        if (isSeqFall) {
            // Straight downward center arrow
            const x  = CX;
            const y1 = tops[si] + heights[si];
            const y2 = tops[ti];
            pathD    = `M${x},${y1} V${y2}`;
            labelX   = x + 8; labelY = (y1 + y2) / 2; labelAnchor = 'start';
        } else if (ti > si) {
            // Forward non-sequential — right side
            const lane = fwdLane++;
            const rx   = BLK_X + BLK_W + 28 + lane * 22;
            const y1   = tops[si] + heights[si] / 2 + lane * 8;
            const y2   = tops[ti] + heights[ti] / 2;
            pathD = `M${BLK_X + BLK_W},${y1} H${rx} V${y2} H${BLK_X + BLK_W}`;
            labelX = rx + 4; labelY = (y1 + y2) / 2; labelAnchor = 'start';
        } else {
            // Back edge — left side
            const lane = bkLane++;
            const lx   = BLK_X - 28 - lane * 22;
            const y1   = tops[si] + heights[si] / 2 + lane * 8;
            const y2   = tops[ti] + heights[ti] / 2;
            pathD = `M${BLK_X},${y1} H${lx} V${y2} H${BLK_X}`;
            labelX = lx - 4; labelY = (y1 + y2) / 2; labelAnchor = 'end';
        }

        const shortType = e.type === 'fall-through' ? 'fall'
                        : e.type === 'conditional-true' ? 'cond'
                        : 'jump';

        return `<path d="${pathD}" stroke="${color}" stroke-width="2" fill="none"
                    marker-end="url(#${mid})"/>
                <text x="${labelX}" y="${labelY}" font-size="9" fill="${color}"
                    font-family="monospace" text-anchor="${labelAnchor}">${shortType}</text>`;
    }).join('');

    // Block rectangles
    const blockSvg = blocks.map((b, i) => {
        const bx      = BLK_X;
        const by      = tops[i];
        const bh      = heights[i];
        const isEntry = !b.predecessors.length;
        const isExit  = !b.successors.length;
        const hdrClr  = isEntry ? '#00e5b4' : isExit ? '#f87171' : '#a78bfa';
        const hdrBg   = isEntry ? 'rgba(0,229,180,0.13)' : isExit ? 'rgba(248,113,113,0.13)' : 'rgba(124,90,243,0.13)';
        const roleTag = isEntry ? 'ENTRY' : isExit ? 'EXIT' : `pred: ${b.predecessors.join(',')||'—'}`;

        let svg = `
        <rect x="${bx}" y="${by}" width="${BLK_W}" height="${bh}" rx="6"
              fill="#0c111d" stroke="${hdrClr}" stroke-width="1.5"/>
        <rect x="${bx}" y="${by}" width="${BLK_W}" height="${HDR_H}"
              fill="${hdrBg}" rx="4"/>
        <rect x="${bx}" y="${by + HDR_H - 4}" width="${BLK_W}" height="4"
              fill="${hdrBg}"/>
        <text x="${bx + 12}" y="${by + 22}" font-size="13" font-weight="700"
              font-family="monospace" fill="${hdrClr}">${esc(b.id)}</text>
        <text x="${bx + BLK_W - 10}" y="${by + 22}" font-size="9"
              font-family="monospace" fill="rgba(255,255,255,0.35)"
              text-anchor="end">${esc(roleTag)}</text>`;

        b.instructions.forEach((ln, j) => {
            const ty  = by + HDR_H + PAD_V + j * LINE_H + 13;
            const op  = b.ops[j] || '';
            const clr = op === 'label'                       ? '#fbbf24'
                      : op === 'if_false' || op === 'if_true'? '#fb923c'
                      : op === 'jump'                        ? '#a78bfa'
                      : op === 'print'                       ? '#60a5fa'
                      : op === 'return'                      ? '#f87171'
                      : op === 'func_begin'||op === 'func_end'? '#00e5b4' : '#94a3b8';
            const txt = ln.length > 42 ? ln.slice(0, 40) + '…' : ln;
            svg += `<text x="${bx + 12}" y="${ty}" font-size="11"
                font-family="monospace" fill="${clr}">${esc(txt)}</text>`;
        });

        return svg;
    }).join('');

    return `<div style="overflow:auto;padding:0.75rem 0">
        <svg width="${totalW}" height="${totalH}" xmlns="http://www.w3.org/2000/svg" style="display:block">
            <defs>${markerDefs}</defs>
            ${edgeSvg}
            ${blockSvg}
        </svg>
    </div>`;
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
            <span class="tag tag-info">8086 MASM · DOS INT 21h</span>
        </div>`;
        html += renderASMBlock(asmLines);
    } else {
        // 8086 register reference
        const regs8086 = [
            {reg:'AX', role:'Accumulator',        use:'Arithmetic, MUL/DIV result, INT return value'},
            {reg:'BX', role:'Base',                use:'MUL/DIV divisor, PRINT_INT loop'},
            {reg:'CX', role:'Counter',             use:'LOOP instruction, digit count in PRINT_INT'},
            {reg:'DX', role:'Data',                use:'IDIV remainder, INT 21h DL=char output'},
            {reg:'SI', role:'Source Index',        use:'String/array source pointer'},
            {reg:'DI', role:'Dest Index',          use:'String/array destination pointer'},
            {reg:'SP', role:'Stack Pointer',       use:'Implicit PUSH/POP (auto-managed)'},
            {reg:'BP', role:'Base Pointer',        use:'Stack frame for function parameters'},
            {reg:'DS', role:'Data Segment',        use:'Points to .DATA section (set at MAIN entry)'},
            {reg:'CS', role:'Code Segment',        use:'Current code segment (auto)'},
            {reg:'SS', role:'Stack Segment',       use:'Stack segment (auto via .STACK)'},
        ];
        html += '<div class="ph-label">8086 Register Reference</div>';
        html += '<div class="reg-table">';
        regs8086.forEach(r => {
            html += `<div class="reg-card reg-card-8086">
                <span class="reg-name">${r.reg}</span>
                <span class="reg-role">${esc(r.role)}</span>
                <span class="reg-use">${esc(r.use)}</span>
            </div>`;
        });
        html += '</div>';
        if (Object.keys(regMap).length) {
            html += '<div class="ph-label" style="margin-top:18px">Variable-to-Memory Map (.DATA)</div>';
            html += '<div class="reg-table">';
            Object.entries(regMap).forEach(([v, m]) => {
                html += `<div class="reg-card">
                    <span class="reg-name">${esc(v)}</span>
                    <span class="reg-arrow">&#8594;</span>
                    <span class="reg-var">${esc(m)}</span>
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
const ASM_OPS = ['MOV','ADD','SUB','MUL','IMUL','DIV','IDIV','NEG','NOT','CMP',
                  'JMP','JE','JNE','JG','JL','JGE','JLE','JZ','JNZ','JC','JNC',
                  'PUSH','POP','CALL','RET','LEA','INT','INC','DEC','XOR','AND','OR',
                  'TEST','CWD','CBW','LOOP','NOP','PROC','ENDP','END','DB','DW'];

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
    // 8086 registers
    s = s.replace(/\b(AX|BX|CX|DX|SI|DI|SP|BP|DS|ES|CS|SS|AL|AH|BL|BH|CL|CH|DL|DH)\b/g,
        '<span class="asm-reg">$1</span>');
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

/* ═══════════════════ SIMPLE & ANNOTATED PARSE TREES ════════════════════ */

/* PT node constructors */
function ptNode(label, cls, children) {
    return {kind:'node', label, cls, children: (children||[]).filter(Boolean)};
}
function ptTerm(label, cls) {
    return {kind:'terminal', label, cls: cls||'pt-punct'};
}
function ptAttr(key, val, attrCls) {
    return {kind:'attr', label: `${key} = ${val}`, attrCls: attrCls||'pt-attr-synth'};
}

/* Render a PT node into the same tree-chart HTML structure */
function renderPTNode(n) {
    if (!n) return '';
    if (n.kind === 'terminal') {
        return `<li><div class="tree-node tree-oval pt-term ${n.cls||''}">${esc(n.label)}</div></li>`;
    }
    if (n.kind === 'attr') {
        return `<li><div class="tree-node tree-oval pt-attr ${n.attrCls||''}">${esc(n.label)}</div></li>`;
    }
    const kids = (n.children||[]).filter(Boolean);
    const nodeHtml = `<div class="tree-node tree-oval ${n.cls||''}">${esc(n.label)}</div>`;
    if (!kids.length) return `<li>${nodeHtml}</li>`;
    return `<li>${nodeHtml}<ul>${kids.map(renderPTNode).join('')}</ul></li>`;
}

/* Public builders */
function buildSimpleParseTree(ast) {
    if (!ast) return '<div class="empty-msg">No AST.</div>';
    const root = astToPT(ast, false, null);
    if (!root) return '<div class="empty-msg">Empty tree.</div>';
    return `<div style="overflow:auto"><div class="tree-chart"><ul>${renderPTNode(root)}</ul></div></div>`;
}

function buildAnnotatedParseTree(ast, semData) {
    if (!ast) return '<div class="empty-msg">No AST.</div>';
    const root = astToPT(ast, true, semData);
    if (!root) return '<div class="empty-msg">Empty tree.</div>';
    return `<div style="overflow:auto"><div class="tree-chart"><ul>${renderPTNode(root)}</ul></div></div>`;
}

/* Helper: literal category (no value shown in simple mode) */
function _litCat(node) {
    return {int:'IntegerLiteral',float:'FloatLiteral',string:'StringLiteral',
            char:'CharLiteral',bool:'BoolLiteral'}[node.type] || 'Literal';
}
function _typeLabel(t) {
    return {int:'integer',float:'float',string:'string',
            char:'char',bool:'boolean'}[t] || t || '?';
}

/* Core transform: AST node → PT node */
function astToPT(node, ann, sem) {
    if (!node || typeof node !== 'object') return null;
    const n    = node.node;
    const syms = sem?.symbols || [];
    const sym  = name => syms.find(s => s.name === name) || null;

    switch(n) {
        case 'Program': {
            const body = (node.body||[]).map(s => astToPT(s, ann, sem)).filter(Boolean);
            return ptNode('Program', 'tnc-program', [
                ptTerm('nova', 'pt-kw'), ...body, ptTerm('close', 'pt-kw')]);
        }

        case 'VarDecl': {
            const s = sym(node.name);
            const dtAttr  = ann ? [ptAttr('type', _typeLabel(s?.type||node.kind), 'pt-attr-synth')] : [];
            const idAttr  = ann && s ? [
                ptAttr('name',     s.name,         'pt-attr-term'),
                ptAttr('datatype', s.type,          'pt-attr-synth'),
                ptAttr('scope',    s.scope,         'pt-attr-inh'),
            ] : [];
            const kids = [
                ptNode('DataType',   'pt-kw',    [ptTerm(node.kind, 'pt-kw'), ...dtAttr]),
                ptNode('Identifier', 'pt-ident', [ptTerm(node.name, 'pt-ident-name'), ...idAttr]),
            ];
            if (node.init) {
                kids.push(ptTerm('=', 'pt-op'));
                kids.push(ptNode('Expression', 'pt-expr',
                    [astToPT(node.init, ann, sem)].filter(Boolean)));
            }
            kids.push(ptTerm(';', 'pt-punct'));
            if (ann && s) {
                kids.push(ptAttr('id',       s.name,  'pt-attr-synth'));
                kids.push(ptAttr('datatype', s.type,  'pt-attr-synth'));
            }
            return ptNode('Declaration', 'tnc-keyword', kids);
        }

        case 'Assignment': {
            const s = sym(node.name);
            const idAttr = ann && s ? [
                ptAttr('name', s.name, 'pt-attr-term'),
                ptAttr('datatype', s.type, 'pt-attr-synth'),
            ] : [];
            return ptNode('Assignment', 'tnc-op', [
                ptNode('Identifier', 'pt-ident', [ptTerm(node.name,'pt-ident-name'), ...idAttr]),
                ptTerm('=', 'pt-op'),
                ptNode('Expression', 'pt-expr', [astToPT(node.value, ann, sem)].filter(Boolean)),
                ptTerm(';', 'pt-punct'),
            ]);
        }

        case 'Literal': {
            if (!ann) return ptNode(_litCat(node), 'tnc-literal', []);
            return ptNode(_litCat(node), 'tnc-literal', [
                ptAttr('value',    String(node.value),  'pt-attr-term'),
                ptAttr('datatype', _typeLabel(node.type),'pt-attr-synth'),
                ptAttr('kind',     'synthesized',        'pt-attr-synth'),
            ]);
        }

        case 'Identifier': {
            const s = sym(node.name);
            const attrs = ann && s ? [
                ptAttr('name',     s.name,  'pt-attr-term'),
                ptAttr('datatype', s.type,  'pt-attr-synth'),
                ptAttr('scope',    s.scope, 'pt-attr-inh'),
            ] : [];
            return ptNode('Identifier', 'pt-ident',
                [ptTerm(node.name, 'pt-ident-name'), ...attrs]);
        }

        case 'BinaryOp': {
            const kids = [
                astToPT(node.left,  ann, sem),
                ptTerm(node.op, 'pt-op'),
                astToPT(node.right, ann, sem),
            ].filter(Boolean);
            if (ann) kids.push(ptAttr('op', node.op, 'pt-attr-term'));
            return ptNode('Expression', 'tnc-op', kids);
        }

        case 'UnaryOp':
            return ptNode('UnaryExpr', 'tnc-op', [
                ptTerm(node.op, 'pt-op'),
                astToPT(node.operand, ann, sem)].filter(Boolean));

        case 'PostfixOp':
            return ptNode('PostfixExpr', 'tnc-op', [
                astToPT(node.operand, ann, sem),
                ptTerm(node.op, 'pt-op')].filter(Boolean));

        case 'Show': {
            return ptNode('ShowStatement', 'tnc-keyword', [
                ptTerm('show', 'pt-kw'),
                ptTerm('(', 'pt-punct'),
                ptNode('Expression', 'pt-expr', [astToPT(node.expr, ann, sem)].filter(Boolean)),
                ptTerm(')', 'pt-punct'),
                ptTerm(';', 'pt-punct'),
            ]);
        }

        case 'Take':
            return ptNode('TakeStatement', 'tnc-keyword', [
                ptTerm('take', 'pt-kw'),
                ptNode('Identifier', 'pt-ident', [ptTerm(node.name, 'pt-ident-name')]),
                ptTerm(';', 'pt-punct'),
            ]);

        case 'If': {
            const kids = [
                ptTerm('check', 'pt-kw'),
                ptTerm('(', 'pt-punct'),
                astToPT(node.cond, ann, sem),
                ptTerm(')', 'pt-punct'),
                ptNode('Block', 'tnc-block',
                    (node.then||[]).map(s => astToPT(s, ann, sem)).filter(Boolean)),
            ].filter(Boolean);
            if (node.else?.length) {
                kids.push(ptTerm('otherwise', 'pt-kw'));
                kids.push(ptNode('Block', 'tnc-block',
                    node.else.map(s => astToPT(s, ann, sem)).filter(Boolean)));
            }
            return ptNode('IfStatement', 'tnc-cond', kids);
        }

        case 'While':
            return ptNode('WhileStatement', 'tnc-cond', [
                ptTerm('repeat', 'pt-kw'),
                ptTerm('(', 'pt-punct'),
                astToPT(node.cond, ann, sem),
                ptTerm(')', 'pt-punct'),
                ptNode('Block', 'tnc-block',
                    (node.body||[]).map(s => astToPT(s, ann, sem)).filter(Boolean)),
            ].filter(Boolean));

        case 'For': {
            const kids = [ptTerm('cycle','pt-kw'), ptTerm('(','pt-punct')];
            if (node.init)   kids.push(astToPT(node.init,   ann, sem));
            kids.push(ptTerm(';','pt-punct'));
            if (node.cond)   kids.push(astToPT(node.cond,   ann, sem));
            kids.push(ptTerm(';','pt-punct'));
            if (node.update) kids.push(astToPT(node.update, ann, sem));
            kids.push(ptTerm(')','pt-punct'));
            kids.push(ptNode('Block','tnc-block',
                (node.body||[]).map(s=>astToPT(s,ann,sem)).filter(Boolean)));
            return ptNode('ForStatement', 'tnc-cond', kids.filter(Boolean));
        }

        case 'Return': {
            const kids = [ptTerm('send','pt-kw')];
            if (node.value) kids.push(astToPT(node.value, ann, sem));
            kids.push(ptTerm(';','pt-punct'));
            return ptNode('ReturnStatement', 'tnc-cond', kids.filter(Boolean));
        }

        case 'Break':
            return ptNode('BreakStatement', 'tnc-cond',
                [ptTerm('stop','pt-kw'), ptTerm(';','pt-punct')]);

        case 'Continue':
            return ptNode('ContinueStatement', 'tnc-cond',
                [ptTerm('skip','pt-kw'), ptTerm(';','pt-punct')]);

        case 'Increment':
            return ptNode('IncrDecr', 'tnc-op', [
                ptNode('Identifier', 'pt-ident', [ptTerm(node.name,'pt-ident-name')]),
                ptTerm(node.op, 'pt-op'),
                ptTerm(';','pt-punct'),
            ]);

        case 'FuncDecl': {
            const paramNodes = (node.params||[]).map(p =>
                ptNode('Parameter', 'tnc-keyword', [
                    ptTerm(p.kind, 'pt-kw'),
                    ptNode('Identifier', 'pt-ident', [
                        ptTerm(p.name, 'pt-ident-name'),
                        ...(ann ? [ptAttr('datatype', p.kind, 'pt-attr-inh')] : []),
                    ]),
                ]));
            const s = sym(node.name);
            return ptNode('FunctionDecl', 'tnc-keyword', [
                ptTerm('task', 'pt-kw'),
                ptNode('Identifier', 'pt-ident', [
                    ptTerm(node.name, 'pt-ident-name'),
                    ...(ann && s ? [ptAttr('name', s.name, 'pt-attr-term')] : []),
                ]),
                ptTerm('(','pt-punct'),
                ...paramNodes,
                ptTerm(')','pt-punct'),
                ptNode('Block','tnc-block',
                    (node.body||[]).map(s=>astToPT(s,ann,sem)).filter(Boolean)),
            ]);
        }

        case 'Call': {
            const argKids = [];
            (node.args||[]).forEach((a,i) => {
                if (i>0) argKids.push(ptTerm(',','pt-punct'));
                const an = astToPT(a, ann, sem);
                if (an) argKids.push(an);
            });
            return ptNode('FunctionCall', 'tnc-block', [
                ptNode('Identifier','pt-ident',[ptTerm(node.func,'pt-ident-name')]),
                ptTerm('(','pt-punct'),
                ...argKids,
                ptTerm(')','pt-punct'),
            ]);
        }

        case 'ExprStmt':
            return astToPT(node.expr, ann, sem);

        default:
            return ptNode(n||'?', 'tnc-default', []);
    }
}

/* ═══════════════════════ PARSER VISUALIZATION ═══════════════════════════ */

/* ── Grammar display ─────────────────────────────────────────────────── */
function renderGrammar(viz) {
    const grammar = viz.grammar || [];
    const conflicts = viz.conflicts || [];
    const modeLabel = {LR0:'LR(0)',SLR1:'SLR(1)',LALR1:'LALR(1)',CLR1:'CLR(1)'}[viz.mode] || viz.mode;
    let html = `<div class="tag-row">
        <span class="tag tag-ok">${modeLabel} Parser</span>
        <span class="tag tag-info">${grammar.length} productions</span>
        <span class="tag tag-info">${viz.num_states} states</span>
        ${conflicts.length ? `<span class="tag tag-warn">⚠ ${conflicts.length} conflict(s)</span>` : ''}
    </div>`;
    html += '<div class="viz-section-title">Augmented Grammar</div>';
    html += '<div class="grammar-list">';
    grammar.forEach(g => {
        const rhs = g.rhs.join(' ');
        html += `<div class="grammar-rule">
            <span class="gr-idx">[${g.index}]</span>
            <span class="gr-lhs">${esc(g.lhs)}</span>
            <span class="gr-arrow">→</span>
            <span class="gr-rhs">${esc(rhs)}</span>
        </div>`;
    });
    html += '</div>';
    if (conflicts.length) {
        html += '<div class="viz-section-title" style="color:var(--orange)">Conflicts</div>';
        html += '<ul class="changes-list">';
        conflicts.forEach(c => { html += `<li class="change-item">${esc(c)}</li>`; });
        html += '</ul>';
    }
    setOutputHTML(html);
}

/* ── FIRST / FOLLOW sets ─────────────────────────────────────────────── */
function renderFirstFollow(viz) {
    const first  = viz.first_sets  || {};
    const follow = viz.follow_sets || {};
    const nts    = Object.keys(first).sort();
    let html = `<div class="tag-row">
        <span class="tag tag-ok">FIRST &amp; FOLLOW Sets</span>
        <span class="tag tag-info">${nts.length} nonterminals</span>
    </div>`;
    html += '<div class="ff-grid">';
    nts.forEach(nt => {
        const f1 = (first[nt] || []).join(', ') || '∅';
        const f2 = (follow[nt] || []).join(', ') || '∅';
        html += `<div class="ff-card">
            <div class="ff-nt">${esc(nt)}</div>
            <div class="ff-row"><span class="ff-lbl">FIRST</span><span class="ff-set">{${esc(f1)}}</span></div>
            <div class="ff-row"><span class="ff-lbl">FOLLOW</span><span class="ff-set">{${esc(f2)}}</span></div>
        </div>`;
    });
    html += '</div>';
    setOutputHTML(html);
}

/* ── Item Sets / DFA ─────────────────────────────────────────────────── */
function renderItemSets(viz) {
    const states = viz.item_sets || [];
    const mode   = viz.mode || 'SLR1';
    const modeLabel = {LR0:'LR(0)',SLR1:'SLR(1)',LALR1:'LALR(1)',CLR1:'CLR(1)'}[mode] || mode;
    const LIMIT = 50;
    const shown = states.slice(0, LIMIT);
    let html = `<div class="tag-row">
        <span class="tag tag-ok">${modeLabel} — ${states.length} States (DFA)</span>
        ${states.length > LIMIT ? `<span class="tag tag-warn">Showing first ${LIMIT}</span>` : ''}
    </div>`;
    html += '<div class="dfa-grid">';
    shown.forEach(s => {
        const transEntries = Object.entries(s.transitions || {});
        html += `<div class="dfa-state">
            <div class="dfa-state-hdr">State I<sub>${s.state}</sub></div>
            <div class="dfa-items">`;
        (s.items || []).forEach(item => {
            const hi = item.replace(/•/g, '<span class="dfa-dot">•</span>');
            const isKernel = item.includes('•') && !item.match(/→\s*•\s*\w/);
            html += `<div class="dfa-item${isKernel ? '' : ' dfa-closure'}">${hi}</div>`;
        });
        html += '</div>';
        if (transEntries.length) {
            html += '<div class="dfa-trans">';
            transEntries.forEach(([sym, tgt]) => {
                const cls = sym === '$' ? 'trans-eof' :
                            /^[A-Z']/.test(sym) ? 'trans-nt' : 'trans-t';
                html += `<span class="dfa-tr ${cls}">${esc(sym)} → I<sub>${tgt}</sub></span>`;
            });
            html += '</div>';
        }
        html += '</div>';
    });
    html += '</div>';
    setOutputHTML(html);
}

/* ── Action Table ────────────────────────────────────────────────────── */
function renderActionTable(viz) {
    const rows  = viz.action_table || [];
    const terms = viz.table_terminals || [];
    if (!rows.length) { setOutputHTML('<div class="empty-msg">No action table.</div>'); return; }
    let html = `<div class="tag-row">
        <span class="tag tag-ok">ACTION Table</span>
        <span class="tag tag-info">${rows.length} states × ${terms.length} terminals</span>
    </div>`;
    html += '<div class="tbl-scroll"><table class="lr-table"><thead><tr>';
    html += '<th class="lr-state-hdr">State</th>';
    terms.forEach(t => { html += `<th>${esc(t)}</th>`; });
    html += '</tr></thead><tbody>';
    rows.forEach(row => {
        html += `<tr><td class="lr-state-num">${row.state}</td>`;
        terms.forEach(t => {
            const v   = row[`a_${t}`] || '';
            const cls = v.startsWith('s') ? 'act-s' :
                        v.startsWith('r') ? 'act-r' :
                        v === 'acc'       ? 'act-acc' : '';
            html += `<td class="${cls}">${esc(v)}</td>`;
        });
        html += '</tr>';
    });
    html += '</tbody></table></div>';
    if (viz.grammar) {
        html += '<div class="viz-section-title" style="margin-top:1rem">Production Legend</div>';
        html += '<div class="prod-legend">';
        (viz.grammar || []).forEach(g => {
            html += `<div class="prod-leg-row"><span class="gr-idx">[${g.index}]</span> ${esc(g.text)}</div>`;
        });
        html += '</div>';
    }
    setOutputHTML(html);
}

/* ── GOTO Table ──────────────────────────────────────────────────────── */
function renderGotoTable(viz) {
    const rows  = viz.action_table || [];
    const nts   = (viz.table_nonterminals || []).filter(nt => nt !== "S'");
    if (!rows.length) { setOutputHTML('<div class="empty-msg">No GOTO table.</div>'); return; }
    let html = `<div class="tag-row">
        <span class="tag tag-ok">GOTO Table</span>
        <span class="tag tag-info">${rows.length} states × ${nts.length} nonterminals</span>
    </div>`;
    html += '<div class="tbl-scroll"><table class="lr-table"><thead><tr>';
    html += '<th class="lr-state-hdr">State</th>';
    nts.forEach(nt => { html += `<th>${esc(nt)}</th>`; });
    html += '</tr></thead><tbody>';
    rows.forEach(row => {
        html += `<tr><td class="lr-state-num">${row.state}</td>`;
        nts.forEach(nt => {
            const v = row[`g_${nt}`] || '';
            html += `<td class="${v ? 'goto-val' : ''}">${esc(v)}</td>`;
        });
        html += '</tr>';
    });
    html += '</tbody></table></div>';
    setOutputHTML(html);
}

/* ── Parse Trace ─────────────────────────────────────────────────────── */
let _traceData = [];

function renderParseTrace(viz) {
    _traceData = viz.parse_trace || [];
    _traceStep  = 0;
    if (_traceTimer) { clearInterval(_traceTimer); _traceTimer = null; }

    const errors = viz.errors || [];
    const total  = _traceData.length;
    let html = `<div class="tag-row">
        <span class="tag tag-ok">Parse Trace — ${total} steps</span>
        ${errors.length ? `<span class="tag tag-err">✖ ${errors[0]}</span>` : ''}
    </div>`;
    html += `<div class="trace-controls" id="traceControls">
        <button class="btn-trace" id="trcFirst" title="First step">⏮</button>
        <button class="btn-trace" id="trcPrev"  title="Previous">◀</button>
        <button class="btn-trace" id="trcPlay"  title="Play">▶ Play</button>
        <button class="btn-trace" id="trcNext"  title="Next">▶</button>
        <button class="btn-trace" id="trcLast"  title="Last step">⏭</button>
        <span class="trace-counter" id="trcCounter">Step 0 / ${total}</span>
    </div>`;
    html += '<div class="tbl-scroll"><table class="lr-table trace-table"><thead><tr>';
    ['Step','Stack','Input Buffer','Action'].forEach(h => { html += `<th>${h}</th>`; });
    html += '</tr></thead><tbody id="traceBody">';
    _traceData.forEach((step, idx) => {
        const cls = step.type === 'shift'  ? 'tr-shift' :
                    step.type === 'reduce' ? 'tr-reduce' :
                    step.type === 'accept' ? 'tr-accept' : 'tr-error';
        html += `<tr class="trace-row ${cls}" id="trc-${idx}" data-idx="${idx}">
            <td class="tr-step">${step.step}</td>
            <td class="tr-stack"><code>${esc(step.stack)}</code></td>
            <td class="tr-input"><code>${esc(step.input)}</code></td>
            <td class="tr-action">${esc(step.action)}</td>
        </tr>`;
    });
    html += '</tbody></table></div>';
    setOutputHTML(html);

    // Wire controls
    document.getElementById('trcFirst').addEventListener('click', () => gotoTraceStep(0));
    document.getElementById('trcPrev') .addEventListener('click', () => gotoTraceStep(_traceStep - 1));
    document.getElementById('trcNext') .addEventListener('click', () => gotoTraceStep(_traceStep + 1));
    document.getElementById('trcLast') .addEventListener('click', () => gotoTraceStep(_traceData.length - 1));
    document.getElementById('trcPlay') .addEventListener('click', toggleTracePlay);

    if (_traceData.length) gotoTraceStep(0);
}

function gotoTraceStep(idx) {
    if (!_traceData.length) return;
    _traceStep = Math.max(0, Math.min(idx, _traceData.length - 1));
    // Highlight active row
    document.querySelectorAll('.trace-row').forEach((r, i) => {
        r.classList.toggle('tr-active', i === _traceStep);
    });
    const activeRow = document.getElementById(`trc-${_traceStep}`);
    if (activeRow) activeRow.scrollIntoView({block:'nearest',behavior:'smooth'});
    const counter = document.getElementById('trcCounter');
    if (counter) counter.textContent = `Step ${_traceStep+1} / ${_traceData.length}`;
}

function toggleTracePlay() {
    const btn = document.getElementById('trcPlay');
    if (_traceTimer) {
        clearInterval(_traceTimer); _traceTimer = null;
        if (btn) btn.textContent = '▶ Play';
    } else {
        if (btn) btn.textContent = '⏸ Pause';
        _traceTimer = setInterval(() => {
            if (_traceStep >= _traceData.length - 1) {
                clearInterval(_traceTimer); _traceTimer = null;
                if (btn) btn.textContent = '▶ Play';
            } else {
                gotoTraceStep(_traceStep + 1);
            }
        }, 300);
    }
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
