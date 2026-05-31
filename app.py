from flask import Flask, render_template, request, jsonify
from tokenizer import tokenize

app = Flask(__name__)

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/tokenize', methods=['POST'])
def tokenize_code():
    code = request.form['code']
    tokens = tokenize(code)
    return jsonify(tokens)

if __name__ == '__main__':
    app.run(debug=True)