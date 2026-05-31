from tokenizer import tokenize

input_string = """
nova {
    num age = 20;
    decimal marks = 85.5;
    word name = "NovaLang";
    flag isAdult = yes;

    check (age >= 18) {
        show("Eligible");
    } otherwise {
        show("Not Eligible");
    }
}
close
"""

tokens = tokenize(input_string)
for token in tokens:
    print(token)