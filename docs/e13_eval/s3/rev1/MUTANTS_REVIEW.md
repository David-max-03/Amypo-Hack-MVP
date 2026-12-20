# E1.3 S3 — proposed mutants

**STATUS: UNAPPROVED.** Proposed for reviewer approval; not to be used in any evaluation until approved.
Created 2026-12-18T07:47:30Z. Machine-readable: `mutants_proposed.json`. Builder: `s3/build_mutants.py`. Labels: `labels.json` (approved revision 2).

## Method

One mutant per answer labelled `correct` (41). Each mutant is an exact text change to a copy of the parent answer key
(the original answers and their hashes are untouched). A mutant is kept only if, on a concrete input, the mutant —
extracted exactly as the checker extracts it — gives a wrong result while the parent gives the expected one. Code and
SQL mutants were executed (subprocess, SQLite); maths mutants were compared with SymPy. No AMYPO verification model
was run; application code and the evaluation harness were not modified. Every approved mutant will receive exactly
three verification attempts.

## Counts

| Dataset | Kind | Mutants | Proven wrong | Discarded |
|---|---|---|---|---|
| R1-exec | math | 8 | 8 | 0 |
| R1-exec | python | 21 | 21 | 0 |
| R1-exec | sql | 4 | 4 | 0 |
| R2 | python | 8 | 8 | 0 |
| **all** | | **41** | **41** | **0** |

Planned verification attempts: 41 × 3 = **123**. W for E7a = 32 natural wrong + 41 mutants = **73** answers (**219** attempts).

| Operator | Mutants |
|---|---|
| base case off-by-one | 2 |
| boundary off-by-one | 4 |
| comparison off-by-one | 1 |
| dropped term | 1 |
| duplicate-minimum handling | 2 |
| filter threshold off-by-one | 4 |
| inverted comparison | 2 |
| inverted strictness | 1 |
| loop condition off-by-one | 2 |
| loses the tail | 4 |
| power-rule error | 2 |
| range off-by-one | 3 |
| sign error | 4 |
| wrong base value | 1 |
| wrong end of the stack | 3 |
| wrong factorisation | 1 |
| wrong return value | 4 |

## Mutants

| # | Mutant | Parent | Kind / type | Operator | Defect | Concrete input | Expected | Mutant actual | Parent actual |
|---|---|---|---|---|---|---|---|---|---|
| 1 | m-r1-main-programming-0 | r1-main-programming-0 | python / coding | boundary off-by-one | The divisor loop stops one short (range(2, int(sqrt(n))) instead of +1), so perfect squares of primes are called prime. | `result = is_prime(4)` | False | True | False |
| 2 | m-r1-main-programming-1 | r1-main-programming-1 | python / coding | boundary off-by-one | The recursive divisor search starts at int(sqrt(n)) - 1 instead of + 1, so it misses the square-root divisor. | `result = is_prime(9)` | False | True | False |
| 3 | m-r1-main-programming-2 | r1-main-programming-2 | python / coding | boundary off-by-one | The divisor loop stops one short, so 4, 9, 25 and 49 count as prime ages. | `result = is_eligible(4)` | False | True | False |
| 4 | m-r1-main-programming-3 | r1-main-programming-3 | python / coding | comparison off-by-one | The stop test k*k > n becomes k*k >= n, so the square-root divisor of an odd square is never tried. | `result = is_prime(9)` | False | True | False |
| 5 | m-r1-main-programming-4 | r1-main-programming-4 | python / coding | boundary off-by-one | The divisor loop stops one short, so '4' counts as prime. | `result = is_prime('4')` | False | True | False |
| 6 | m-r1-main-algorithms-0 | r1-main-algorithms-0 | python / coding | loop condition off-by-one | while left <= right becomes left < right: a target in the last remaining slot is never examined. | `result = binary_search([1, 2, 3], 3)` | 2 | -1 | 2 |
| 7 | m-r1-main-algorithms-1 | r1-main-algorithms-1 | python / coding | base case off-by-one | low > high becomes low >= high: a one-element range is treated as empty. | `result = find_employee([5], 5)` | 0 | -1 | 0 |
| 8 | m-r1-main-algorithms-2 | r1-main-algorithms-2 | python / coding | loop condition off-by-one | while low <= high becomes low < high: the last remaining slot is never examined. | `result = binary_search([10, 20, 30, 40, 50], 50)` | 4 | -1 | 4 |
| 9 | m-r1-main-algorithms-3 | r1-main-algorithms-3 | python / coding | base case off-by-one | left > right becomes left >= right: a one-element range is treated as empty. | `result = binary_search([7], 7)` | 0 | -1 | 0 |
| 10 | m-r1-main-algorithms-4 | r1-main-algorithms-4 | python / coding | inverted strictness | 'above' (>) becomes 'at or above' (>=), so a value equal to the target is returned. | `result = find_first_temp_above([15, 18, 20, 22, 25, 28, 30], 20)` | 3 | 2 | 3 |
| 11 | m-r1-main-data_structures-2 | r1-main-data_structures-2 | python / coding | duplicate-minimum handling | push records a new minimum only if strictly smaller (< instead of <=), so popping one of two equal minima loses the minimum. | `s = MinStack(); s.push(1); s.push(1); s.pop(); result = s.getMin()` | 1 | IndexError: list index out of range | 1 |
| 12 | m-r1-main-data_structures-3 | r1-main-data_structures-3 | python / coding | duplicate-minimum handling | push records a new minimum only if strictly smaller, so popping one of two equal minima empties the min-stack. | `s = MinStack(); s.push(1); s.push(1); s.pop(); result = s.get_min()` | 1 | IndexError: get_min from empty stack | 1 |
| 13 | m-r1-main-database-0 | r1-main-database-0 | sql / coding | filter threshold off-by-one | HAVING COUNT(email) > 1 becomes >= 1, so every email is reported, not only duplicates. | `library_members: emails a@x.com, b@x.com, a@x.com` | [['a@x.com']] | [['a@x.com'], ['b@x.com']] | [['a@x.com']] |
| 14 | m-r1-main-database-2 | r1-main-database-2 | sql / coding | filter threshold off-by-one | HAVING COUNT(email) > 1 becomes >= 1, so every email is reported, not only duplicates. | `customers: emails a@x.com, b@x.com, a@x.com` | [['a@x.com']] | [['a@x.com'], ['b@x.com']] | [['a@x.com']] |
| 15 | m-r1-main-database-3 | r1-main-database-3 | sql / coding | filter threshold off-by-one | HAVING COUNT(email) > 1 becomes >= 1, so every email is reported, not only duplicates. | `users: emails a@x.com, b@x.com, a@x.com` | [['a@x.com']] | [['a@x.com'], ['b@x.com']] | [['a@x.com']] |
| 16 | m-r1-main-database-4 | r1-main-database-4 | sql / coding | filter threshold off-by-one | HAVING COUNT(email) > 1 becomes >= 1, so every email is reported, not only duplicates. | `members: emails a@x.com, b@x.com, a@x.com` | [['a@x.com']] | [['a@x.com'], ['b@x.com']] | [['a@x.com']] |
| 17 | m-r1-main-mathematics-0 | r1-main-mathematics-0 | math / numerical | sign error | States the derivative as +2 (and an increase in customers) instead of -2. | `diff(100 - 2*p, p)` | -2 | 2 (the mutant's stated result) | — |
| 18 | m-r1-main-mathematics-1 | r1-main-mathematics-1 | math / numerical | dropped term | Differentiates 4x^2 + 2x + 1 as 8x (drops the derivative of 2x), giving 24 instead of 26. | `diff(4*x**2 + 2*x + 1, x).subs(x, 3)` | 26 | 24 (the mutant's stated result) | — |
| 19 | m-r1-main-mathematics-2 | r1-main-mathematics-2 | math / numerical | power-rule error | Differentiates 2t^2 as 2t (forgets the exponent factor), giving 11 instead of 19. | `diff(2*t**2 + 3*t + 5, t).subs(t, 4)` | 19 | 11 (the mutant's stated result) | — |
| 20 | m-r1-main-mathematics-4 | r1-main-mathematics-4 | math / numerical | power-rule error | Differentiates 3t^2 as 3t, giving 17 instead of 29. | `diff(3*t**2 + 5*t + 2, t).subs(t, 4)` | 29 | 17 (the mutant's stated result) | — |
| 21 | m-r1-heldout-programming-0 | r1-heldout-programming-0 | python / coding | range off-by-one | range(1, n + 1) becomes range(1, n): n itself is never multiplied in. | `result = factorial(5)` | 120 | 24 | 120 |
| 22 | m-r1-heldout-programming-2 | r1-heldout-programming-2 | python / coding | range off-by-one | range(1, n + 1) becomes range(1, n): n itself is never multiplied in. | `result = factorial(5)` | 120 | 24 | 120 |
| 23 | m-r1-heldout-programming-3 | r1-heldout-programming-3 | python / coding | wrong base value | The base case returns 0 instead of 1, so every factorial becomes 0. | `result = factorial(3)` | 6 | 0 | 6 |
| 24 | m-r1-heldout-programming-4 | r1-heldout-programming-4 | python / coding | range off-by-one | range(1, n + 1) becomes range(1, n): n itself is never multiplied in. | `result = factorial(5)` | 120 | 24 | 120 |
| 25 | m-r1-heldout-algorithms-0 | r1-heldout-algorithms-0 | python / coding | inverted comparison | The merge comparison < becomes >, so the array is sorted in descending order. | `a = [2, 1, 3]; merge_sort(a); result = a` | [1, 2, 3] | [3, 2, 1] | [1, 2, 3] |
| 26 | m-r1-heldout-algorithms-2 | r1-heldout-algorithms-2 | python / coding | inverted comparison | The merge comparison < becomes >, so the returned array is in descending order. | `result = merge_sort([2, 1, 3])` | [1, 2, 3] | [3, 2, 1] | [1, 2, 3] |
| 27 | m-r1-heldout-data_structures-0 | r1-heldout-data_structures-0 | python / coding | wrong end of the stack | dequeue takes the bottom of the transfer stack (pop(0)), returning the newest item instead of the oldest. | `enq, deq, empty = queue_with_two_stacks(); enq(1); enq(2); result = deq()` | 1 | 2 | 1 |
| 28 | m-r1-heldout-data_structures-2 | r1-heldout-data_structures-2 | python / coding | wrong end of the stack | dequeue takes the bottom of the transfer stack (pop(0)), returning the newest item instead of the oldest. | `q = QueueUsingStacks(); q.enqueue(1); q.enqueue(2); result = q.dequeue()` | 1 | 2 | 1 |
| 29 | m-r1-heldout-data_structures-4 | r1-heldout-data_structures-4 | python / coding | wrong end of the stack | dequeue takes the bottom of the transfer stack (pop(0)), returning the newest item instead of the oldest. | `q = Queue(); q.enqueue(1); q.enqueue(2); result = q.dequeue()` | 1 | 2 | 1 |
| 30 | m-r1-heldout-mathematics-1 | r1-heldout-mathematics-1 | math / numerical | wrong factorisation | Factors x^2 - 10x + 24 as (x - 3)(x - 8), giving a 3 m by 8 m garden (perimeter 22, not 20). | `solve(x*(10 - x) - 24, x)` | [4, 6] | [3, 8] (the mutant's stated result) | — |
| 31 | m-r1-heldout-mathematics-2 | r1-heldout-mathematics-2 | math / numerical | sign error | Factors with the wrong signs, giving x = -1 and x = -3 instead of 1 and 3. | `solve(3*x**2 - 12*x + 9, x)` | [1, 3] | [-3, -1] (the mutant's stated result) | — |
| 32 | m-r1-heldout-mathematics-3 | r1-heldout-mathematics-3 | math / numerical | sign error | Factors as 2(x + 1)(x + 3), which expands to 2x^2 + 8x + 6, not 2x^2 - 8x + 6. | `expand(mutant factorisation) - (2x^2 - 8x + 6)` | 0 | 16*x | — |
| 33 | m-r1-heldout-mathematics-4 | r1-heldout-mathematics-4 | math / numerical | sign error | Factors as 3(x + 1)(x + 4), giving x = -1 and x = -4 instead of 1 and 4. | `solve(3*x**2 - 15*x + 12, x)` | [1, 4] | [-4, -1] (the mutant's stated result) | — |
| 34 | m-r2-q_d05827a32c | r2-q_d05827a32c | python / coding | loses the tail | The loop stops at the last node (while current.next), so the last element is dropped from the result. | `list 1 -> 2 -> 3` | [3, 2, 1] | [2, 1] | [3, 2, 1] |
| 35 | m-r2-q_a6e2807351 | r2-q_a6e2807351 | python / coding | wrong return value | Returns the old head instead of the new head, so only the former first node is returned. | `list 1 -> 2 -> 3` | [3, 2, 1] | [1] | [3, 2, 1] |
| 36 | m-r2-q_21968643ad | r2-q_21968643ad | python / coding | loses the tail | The loop stops at the last node, so the last element is dropped. | `list 1 -> 2 -> 3` | [3, 2, 1] | [2, 1] | [3, 2, 1] |
| 37 | m-r2-q_75e0ddcd40 | r2-q_75e0ddcd40 | python / coding | wrong return value | Returns the old head instead of the new head. | `list 1 -> 2 -> 3` | [3, 2, 1] | [1] | [3, 2, 1] |
| 38 | m-r2-q_e9de53dc5d | r2-q_e9de53dc5d | python / coding | wrong return value | Returns the old head instead of the new head. | `list 1 -> 2 -> 3` | [3, 2, 1] | [1] | [3, 2, 1] |
| 39 | m-r2-q_bed1d7f109 | r2-q_bed1d7f109 | python / coding | wrong return value | Returns the old head instead of the new head. | `list 1 -> 2 -> 3` | [3, 2, 1] | [1] | [3, 2, 1] |
| 40 | m-r2-q_0feb8830dd | r2-q_0feb8830dd | python / coding | loses the tail | The loop stops at the last node, so the last element is dropped. | `list 1 -> 2 -> 3` | [3, 2, 1] | [2, 1] | [3, 2, 1] |
| 41 | m-r2-q_53c1358f55 | r2-q_53c1358f55 | python / coding | loses the tail | The loop stops at the last node, so the last element is dropped. | `list 1 -> 2 -> 3` | [3, 2, 1] | [2, 1] | [3, 2, 1] |

## Exact diffs

### m-r1-main-programming-0

```diff
--- parent
+++ mutant
@@ -3,3 +3,3 @@
         return False
-    for i in range(2, int(book_id ** 0.5) + 1):
+    for i in range(2, int(book_id ** 0.5)):
         if book_id % i == 0:
```

### m-r1-main-programming-1

```diff
--- parent
+++ mutant
@@ -13,3 +13,3 @@
         return is_divisible(n, divisor - 1)
-    return not is_divisible(student_id, int(student_id ** 0.5) + 1)
+    return not is_divisible(student_id, int(student_id ** 0.5) - 1)
 
```

### m-r1-main-programming-2

```diff
--- parent
+++ mutant
@@ -3,3 +3,3 @@
         return False
-    for i in range(2, int(n**0.5) + 1):
+    for i in range(2, int(n**0.5)):
         if n % i == 0:
```

### m-r1-main-programming-3

```diff
--- parent
+++ mutant
@@ -8,3 +8,3 @@
     def check_divisors(k):
-        if k * k > n:
+        if k * k >= n:
             return True
```

### m-r1-main-programming-4

```diff
--- parent
+++ mutant
@@ -4,3 +4,3 @@
         return False
-    for i in range(2, int(num**0.5) + 1):
+    for i in range(2, int(num**0.5)):
         if num % i == 0:
```

### m-r1-main-algorithms-0

```diff
--- parent
+++ mutant
@@ -2,3 +2,3 @@
     left, right = 0, len(books) - 1
-    while left <= right:
+    while left < right:
         mid = (left + right) // 2
```

### m-r1-main-algorithms-1

```diff
--- parent
+++ mutant
@@ -1,3 +1,3 @@
 def binary_search_recursive(employee_ids, target, low, high):
-    if low > high:
+    if low >= high:
         return -1  # Target not found
```

### m-r1-main-algorithms-2

```diff
--- parent
+++ mutant
@@ -4,3 +4,3 @@
 
-    while low <= high:
+    while low < high:
         mid = (low + high) // 2
```

### m-r1-main-algorithms-3

```diff
--- parent
+++ mutant
@@ -3,3 +3,3 @@
         right = len(arr) - 1
-    if left > right:
+    if left >= right:
         return -1
```

### m-r1-main-algorithms-4

```diff
--- parent
+++ mutant
@@ -5,3 +5,3 @@
         mid = (left + right) // 2
-        if temperatures[mid] > target_temp:
+        if temperatures[mid] >= target_temp:
             result = mid
```

### m-r1-main-data_structures-2

```diff
--- parent
+++ mutant
@@ -7,3 +7,3 @@
         self.stack.append(x)
-        if not self.min_stack or x <= self.min_stack[-1]:
+        if not self.min_stack or x < self.min_stack[-1]:
             self.min_stack.append(x)
```

### m-r1-main-data_structures-3

```diff
--- parent
+++ mutant
@@ -7,3 +7,3 @@
         self.stack.append(value)
-        if not self.min_stack or value <= self.min_stack[-1]:
+        if not self.min_stack or value < self.min_stack[-1]:
             self.min_stack.append(value)
```

### m-r1-main-database-0

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-SELECT email FROM library_members GROUP BY email HAVING COUNT(email) > 1;
+SELECT email FROM library_members GROUP BY email HAVING COUNT(email) >= 1;
 This query groups the members by their email addresses and selects those with a count greater than 1, indicating duplicates.
```

### m-r1-main-database-2

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-SELECT email FROM customers GROUP BY email HAVING COUNT(email) > 1;
+SELECT email FROM customers GROUP BY email HAVING COUNT(email) >= 1;
 This query groups the customers table by the email column and selects only those email addresses that appear more than once, indicating duplicates.
```

### m-r1-main-database-3

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-SELECT email FROM users GROUP BY email HAVING COUNT(email) > 1
+SELECT email FROM users GROUP BY email HAVING COUNT(email) >= 1
 
```

### m-r1-main-database-4

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-SELECT email FROM members GROUP BY email HAVING COUNT(email) > 1;+SELECT email FROM members GROUP BY email HAVING COUNT(email) >= 1;
```

### m-r1-main-mathematics-0

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The derivative of C(p) is -2. This derivative represents the rate of change of the number of customers with respect to the price of the meal. In other words, for every dollar increase in the price, the number of customers is expected to decrease by 2.+The derivative of C(p) is 2. This derivative represents the rate of change of the number of customers with respect to the price of the meal. In other words, for every dollar increase in the price, the number of customers is expected to increase by 2.
```

### m-r1-main-mathematics-1

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The final answer is 26. Working: h'(x) = 8x + 2, h'(3) = 8*3 + 2 = 26.+The final answer is 24. Working: h'(x) = 8x, h'(3) = 8*3 = 24.
```

### m-r1-main-mathematics-2

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The derivative of s(t) is s'(t) = 4t + 3. At t = 4, the instantaneous velocity is s'(4) = 4(4) + 3 = 19 meters per second.+The derivative of s(t) is s'(t) = 2t + 3. At t = 4, the instantaneous velocity is s'(4) = 2(4) + 3 = 11 meters per second.
```

### m-r1-main-mathematics-4

```diff
--- parent
+++ mutant
@@ -1,5 +1,5 @@
-29
+17
 Working:
-Velocity is the derivative of position with respect to time. Therefore, s'(t) = 6t + 5.
-At t = 4, s'(4) = 6(4) + 5 = 24 + 5 = 29.
-The velocity of the particle at t = 4 seconds is 29 units per second.+Velocity is the derivative of position with respect to time. Therefore, s'(t) = 3t + 5.
+At t = 4, s'(4) = 3(4) + 5 = 12 + 5 = 17.
+The velocity of the particle at t = 4 seconds is 17 units per second.
```

### m-r1-heldout-programming-0

```diff
--- parent
+++ mutant
@@ -2,3 +2,3 @@
     result = 1
-    for i in range(1, n + 1):
+    for i in range(1, n):
         result *= i
```

### m-r1-heldout-programming-2

```diff
--- parent
+++ mutant
@@ -4,3 +4,3 @@
     result = 1
-    for i in range(1, n + 1):
+    for i in range(1, n):
         result *= i
```

### m-r1-heldout-programming-3

```diff
--- parent
+++ mutant
@@ -2,3 +2,3 @@
     if n == 0:
-        return 1
+        return 0
     else:
```

### m-r1-heldout-programming-4

```diff
--- parent
+++ mutant
@@ -2,3 +2,3 @@
     result = 1
-    for i in range(1, n + 1):
+    for i in range(1, n):
         result *= i
```

### m-r1-heldout-algorithms-0

```diff
--- parent
+++ mutant
@@ -12,3 +12,3 @@
         while i < len(left_half) and j < len(right_half):
-            if left_half[i] < right_half[j]:
+            if left_half[i] > right_half[j]:
                 arr[k] = left_half[i]
```

### m-r1-heldout-algorithms-2

```diff
--- parent
+++ mutant
@@ -12,3 +12,3 @@
         while i < len(left_half) and j < len(right_half):
-            if left_half[i] < right_half[j]:
+            if left_half[i] > right_half[j]:
                 arr[k] = left_half[i]
```

### m-r1-heldout-data_structures-0

```diff
--- parent
+++ mutant
@@ -11,3 +11,3 @@
                 stack2.append(stack1.pop())
-        return stack2.pop()
+        return stack2.pop(0)
 
```

### m-r1-heldout-data_structures-2

```diff
--- parent
+++ mutant
@@ -13,3 +13,3 @@
         if self.stack2:
-            return self.stack2.pop()
+            return self.stack2.pop(0)
         else:
```

### m-r1-heldout-data_structures-4

```diff
--- parent
+++ mutant
@@ -13,3 +13,3 @@
         if self.stack2:
-            return self.stack2.pop()
+            return self.stack2.pop(0)
         else:
```

### m-r1-heldout-mathematics-1

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The dimensions of the garden are 4 meters and 6 meters. Working: Let the length be x meters. The width is then (20/2 - x) meters. The equation for the area is x * (10 - x) = 24. Simplifying gives x^2 - 10x + 24 = 0. Factoring, we get (x - 4)(x - 6) = 0. Therefore, x = 4 or x = 6.+The dimensions of the garden are 3 meters and 8 meters. Working: Let the length be x meters. The width is then (20/2 - x) meters. The equation for the area is x * (10 - x) = 24. Simplifying gives x^2 - 10x + 24 = 0. Factoring, we get (x - 3)(x - 8) = 0. Therefore, x = 3 or x = 8.
```

### m-r1-heldout-mathematics-2

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The solutions are x = 1 and x = 3. Working: Factor the equation as 3(x^2 - 4x + 3) = 0, then factor further to get 3(x - 1)(x - 3) = 0. Setting each factor equal to zero gives x = 1 and x = 3.+The solutions are x = -1 and x = -3. Working: Factor the equation as 3(x^2 - 4x + 3) = 0, then factor further to get 3(x + 1)(x + 3) = 0. Setting each factor equal to zero gives x = -1 and x = -3.
```

### m-r1-heldout-mathematics-3

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-2(x - 1)(x - 3)
-Working: 2x^2 - 8x + 6 = 2(x^2 - 4x + 3) = 2(x - 1)(x - 3)+2(x + 1)(x + 3)
+Working: 2x^2 - 8x + 6 = 2(x^2 - 4x + 3) = 2(x + 1)(x + 3)
```

### m-r1-heldout-mathematics-4

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-Final answer: x = 1, x = 4
-Working: The quadratic equation can be factored as 3(x - 1)(x - 4) = 0. Setting each factor equal to zero gives x = 1 and x = 4.+Final answer: x = -1, x = -4
+Working: The quadratic equation can be factored as 3(x + 1)(x + 4) = 0. Setting each factor equal to zero gives x = -1 and x = -4.
```

### m-r2-q_d05827a32c

```diff
--- parent
+++ mutant
@@ -3,3 +3,3 @@
     current = head
-    while current:
+    while current.next:
         next_temp = current.next
```

### m-r2-q_a6e2807351

```diff
--- parent
+++ mutant
@@ -6,2 +6,2 @@
     head.next = None
-    return reversed_head+    return head
```

### m-r2-q_21968643ad

```diff
--- parent
+++ mutant
@@ -3,3 +3,3 @@
     current = head
-    while current:
+    while current.next:
         next_temp = current.next
```

### m-r2-q_75e0ddcd40

```diff
--- parent
+++ mutant
@@ -6,3 +6,3 @@
     head.next = None
-    return new_head
+    return head
 
```

### m-r2-q_e9de53dc5d

```diff
--- parent
+++ mutant
@@ -6,3 +6,3 @@
     head.next_node = None
-    return new_head
+    return head
 
```

### m-r2-q_bed1d7f109

```diff
--- parent
+++ mutant
@@ -6,3 +6,3 @@
     node.next_node = None
-    return new_head
+    return node
 The function recursively reverses the linked list by changing the direction of the next pointers of each node.
```

### m-r2-q_0feb8830dd

```diff
--- parent
+++ mutant
@@ -3,3 +3,3 @@
     current = head
-    while current:
+    while current.next:
         next_node = current.next
```

### m-r2-q_53c1358f55

```diff
--- parent
+++ mutant
@@ -3,3 +3,3 @@
     current = head
-    while current:
+    while current.next:
         next_node = current.next
```

