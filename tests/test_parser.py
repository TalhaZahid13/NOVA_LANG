from tokenizer import tokenize
from parser import parse
from interpreter import run


def test_simple_program():
    code = '''
    nova {
        num a = 10;
        decimal b = 2.5;
        show(a);
        show(b);
        check (a > 5) {
            show("Yes");
        } otherwise {
            show("No");
        }
    }
    close
    '''
    tokens = tokenize(code)
    ast, errors = parse(tokens)
    assert not errors
    outputs = run(ast)
    assert outputs[0] == '10'
