from tokenizer import tokenize
from parser import parse


code = '''
nova {
    num a = 1 + 2 * 3;
    num b = (4 + 5) * 6;
    show(a);
    show(b);
}
close
'''

for mode in ('L0', 'L1', 'SLR', 'LR1', 'LALR'):
    ast, errors = parse(tokenize(code), mode=mode)
    print(f'=== {mode} ===')
    print('errors:', errors)
    print('ast:', ast)
