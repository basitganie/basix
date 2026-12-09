code = '''def lcs(a, b):
    m, n = len(a), len(b)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if a[i - 1] == b[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
    return dp[m][n]

counts = {}
for ch in "abca":
    counts[ch] = counts.get(ch, 0) + 1
print(lcs("abc", "ac"), counts)
'''
s = A.Scene(text=code, name='views.py', size=(1280, 720), line_numbers=True)
s.type()
s.trace(step=0.5, max_seconds=30)
