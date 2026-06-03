from flask import Flask, render_template, request, jsonify
from tokenizer import tokenize
from parser import parse
import semantic
import interpreter

app = Flask(__name__)


@app.route('/')
def home():
    return render_template('index.html')


@app.route('/tokenize', methods=['POST'])
def tokenize_code():
    code = request.form['code']
    tokens = tokenize(code)
    return jsonify(tokens)


@app.route('/parse', methods=['POST'])
def parse_code():
    code = request.form['code']
    mode = request.form.get('parserMode', 'L0')
    tokens = tokenize(code)
    ast, errors = parse(tokens, mode=mode)
    if errors:
        return jsonify({'errors': errors}), 400
    return jsonify({'ast': ast})


@app.route('/symbol-table', methods=['POST'])
def symbol_table():
    code = request.form['code']
    mode = request.form.get('parserMode', 'L0')
    tokens = tokenize(code)
    ast, errors = parse(tokens, mode=mode)
    if errors:
        return jsonify({'errors': errors}), 400
    result = semantic.analyze(ast)
    return jsonify(result)


@app.route('/analyze', methods=['POST'])
def analyze_code():
    code = request.form['code']
    mode = request.form.get('parserMode', 'L0')
    tokens = tokenize(code)
    ast, errors = parse(tokens, mode=mode)
    if errors:
        return jsonify({'errors': errors}), 400
    result = semantic.analyze(ast)
    return jsonify(result)


@app.route('/execute', methods=['POST'])
def execute_code():
    code = request.form['code']
    mode = request.form.get('parserMode', 'L0')
    tokens = tokenize(code)
    ast, errors = parse(tokens, mode=mode)
    if errors:
        return jsonify({'errors': errors}), 400
    sres = semantic.analyze(ast)
    if sres.get('errors'):
        return jsonify({'errors': sres['errors']}), 400
    outputs = interpreter.run(ast)
    return jsonify({'outputs': outputs})


if __name__ == '__main__':
    app.run(debug=True)