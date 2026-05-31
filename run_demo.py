from tokenizer import tokenize
from parser import parse
from interpreter import run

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

print('--- SOURCE ---')
print(code)
print('--- TOKENS ---')
tokens = tokenize(code)
print(tokens)
print('--- PARSE ---')
ast, errors = parse(tokens)
print('errors:', errors)
print('ast:', ast)
print('--- RUN ---')
print(run(ast))
