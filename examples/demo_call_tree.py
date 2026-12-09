# function tracer: run real code, animate the call tree
def fib(n):
    return n if n < 2 else fib(n - 1) + fib(n - 2)

def fact(n):
    return 1 if n <= 1 else n * fact(n - 1)

def hanoi(n, a=0, b=1, c=2):
    return 1 if n == 1 else hanoi(n - 1, a, c, b) + 1 + hanoi(n - 1, c, b, a)

s = A.Scene(text="# call trees\n", visible=False)
g, r = s.call_tree(fib, 5)
s.call_tree(fact, 5)
s.call_tree(hanoi, 3)
