def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)

memo = {}

def fast_fib(n):
    if n in memo:
        return memo[n]
    if n < 2:
        return n
    a = fast_fib(n - 1)
    b = fast_fib(n - 2)
    memo[n] = a + b
    return memo[n]

println(fib(10))
println(fast_fib(10))

