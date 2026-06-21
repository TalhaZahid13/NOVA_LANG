# app.py — NovaLang Compiler IDE Backend
# Single /compile endpoint runs the full 6-phase pipeline.

from flask import Flask, render_template, request, jsonify

from tokenizer      import tokenize
from parser         import parse
import semantic
import lr_parsers
from ir_generator   import generate_ir
from optimizer      import optimize
from code_generator import generate_code

app = Flask(__name__)


# ── Utility ───────────────────────────────────────────────────────────────────

def _instr_list_to_json(instrs):
    """Convert TAC instruction dicts to JSON-safe form."""
    out = []
    for i in instrs:
        d = {k: v for k, v in i.items()
             if v is not None and k != 'args' or k == 'args'}
        out.append(d)
    return out


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route('/')
def home():
    return render_template('index.html')


@app.route('/compile', methods=['POST'])
def compile_all():
    """Run the complete compiler pipeline and return all phase results."""
    data = request.get_json(silent=True) or {}
    code = data.get('code', '')

    result = {'success': True, 'phases': {}}

    # ── Phase 1: Lexical Analysis ─────────────────────────────────────────────
    tokens, lex_errors = tokenize(code)
    result['phases']['lexical'] = {
        'tokens': tokens,
        'errors': lex_errors,
        'success': len(lex_errors) == 0,
        'count': len(tokens),
    }

    if lex_errors:
        result['success'] = False
        return jsonify(result)

    # ── Phase 2: Syntax Analysis ──────────────────────────────────────────────
    ast, parse_errors = parse(tokens)
    result['phases']['syntax'] = {
        'ast': ast,
        'errors': parse_errors,
        'success': ast is not None,
    }

    if ast is None:
        result['success'] = False
        return jsonify(result)

    # ── Phase 3: Semantic Analysis ────────────────────────────────────────────
    sem = semantic.analyze(ast)
    result['phases']['semantic'] = {
        'symbols':       sem['symbols'],
        'errors':        sem['errors'],
        'sdd':           sem.get('sdd', []),
        'grammar_rules': sem.get('grammar_rules', []),
        'type_checks':   sem.get('type_checks', []),
        'scopes':        sem.get('scopes', []),
        'success': len(sem['errors']) == 0,
        'count': len(sem['symbols']),
    }

    if sem['errors']:
        result['success'] = False
        return jsonify(result)

    # ── Phase 4: IR / TAC Generation ──────────────────────────────────────────
    ir_instrs = generate_ir(ast)
    result['phases']['ir'] = {
        'instructions': _instr_list_to_json(ir_instrs),
        'text': '\n'.join(i.get('text', '') for i in ir_instrs),
        'count': len(ir_instrs),
        'success': True,
    }

    # ── Phase 5: Optimization ─────────────────────────────────────────────────
    opt = optimize(ir_instrs)
    result['phases']['optimization'] = {
        'before':  _instr_list_to_json(opt['before']),
        'after':   _instr_list_to_json(opt['after']),
        'before_text': '\n'.join(i.get('text', '') for i in opt['before']),
        'after_text':  '\n'.join(i.get('text', '') for i in opt['after']),
        'changes':               opt['changes'],
        'stats':                 opt['stats'],
        'applied_optimizations': opt['applied_optimizations'],
        'before_count':          opt['before_count'],
        'after_count':           opt['after_count'],
        'removed':               opt['removed'],
        'reduction_pct':         opt['reduction_pct'],
        'cfg':                   opt['cfg'],
        'success':               True,
    }

    # ── Phase 6: Code Generation ───────────────────────────────────────────────
    asm = generate_code(opt['after'])
    result['phases']['codegen'] = {
        'assembly':     asm['instructions'],
        'text':         asm['text'],
        'register_map': asm['register_map'],
        'count':        len(asm['instructions']),
        'success': True,
    }

    return jsonify(result)


# ── Legacy single-phase endpoints (kept for compatibility) ─────────────────────

@app.route('/tokenize', methods=['POST'])
def tokenize_endpoint():
    code = (request.get_json(silent=True) or {}).get('code', '') \
           or request.form.get('code', '')
    tokens, errors = tokenize(code)
    if errors:
        return jsonify({'errors': errors}), 400
    return jsonify(tokens)


@app.route('/parse', methods=['POST'])
def parse_endpoint():
    data = request.get_json(silent=True) or {}
    code = data.get('code', '') or request.form.get('code', '')
    tokens, lex_err = tokenize(code)
    if lex_err:
        return jsonify({'errors': lex_err}), 400
    ast, parse_err = parse(tokens)
    if parse_err and ast is None:
        return jsonify({'errors': parse_err}), 400
    return jsonify({'ast': ast, 'warnings': parse_err})


@app.route('/symbol-table', methods=['POST'])
def symbol_table_endpoint():
    data = request.get_json(silent=True) or {}
    code = data.get('code', '') or request.form.get('code', '')
    tokens, lex_err = tokenize(code)
    if lex_err:
        return jsonify({'errors': lex_err}), 400
    ast, parse_err = parse(tokens)
    if ast is None:
        return jsonify({'errors': parse_err}), 400
    sem = semantic.analyze(ast)
    return jsonify(sem)


@app.route('/parse-viz', methods=['POST'])
def parse_viz():
    """Return full LR parser visualization data for the selected parser mode."""
    data        = request.get_json(silent=True) or {}
    code        = data.get('code', '')
    parser_type = data.get('parser_type', 'SLR1')  # LR0 | SLR1 | CLR1 | LALR1

    tokens, lex_errors = tokenize(code)
    if lex_errors:
        return jsonify({'error': lex_errors[0], 'success': False})

    try:
        viz = lr_parsers.build_and_parse_full(tokens, parser_type)
        viz['success'] = True
    except Exception as exc:
        viz = {'success': False, 'error': str(exc)}

    return jsonify(viz)


if __name__ == '__main__':
    app.run(debug=True)
