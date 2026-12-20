# E1.3 S3 — proposed mutants (revision 2)

**STATUS: UNAPPROVED (revision 2).** Proposed for reviewer approval; not to be used in any evaluation until approved.
Created 2026-12-18T08:01:04Z. Machine-readable: `mutants_proposed.json` (with a full `audit` section). Revision 1 is kept in
`s3/rev1/`. Builders: `s3/build_mutants.py` (revision 1), `s3/build_mutants_rev2.py`; audit: `s3/audit_mutants.py`,
`s3/s3_proof_table.py`. Labels: `labels.json` (approved revision 2).

## Revision 2 — what changed

Only the 10 mutants marked REVIEW_REQUIRED by the read-only audit were revised; the other 31 are unchanged. Frozen datasets,
original answer keys, `labels.json`, application code, the checker, its extraction functions and the evaluation harness were
not modified, and no AMYPO verification model was run.

- **main-algorithms-0, main-algorithms-1:** mutation unchanged; the proof now uses the questions' own scenario — a collection
  of 1,000 sorted, unique values (page numbers / employee IDs 1..1000) and a target present in it (page 449, ID 749). Parent
  and mutant both execute; the parent finds it, the mutant returns -1. (Both mutants still find the literal 450 / 750; they
  fail 489 of the 1,000 targets.)
- **main-mathematics-0:** replaced. The previous edit did not reliably change what the checker reads; the new mutation edits
  the stated derivative only (-2 -> -3), which changes the checker's opening result (-2 -> -3).
- **Seven maths mutants:** each reduced to exactly one text edit of the stated result. This deliberately leaves the answer
  inconsistent with its own working; every inconsistency is documented per mutant.

**Correction to the audit report:** the checker's maths verdict reads the *opening* result first (`extract_math_answers`) and
also checks a different concluding result (`concluding_math_answers`). For main-mathematics-0 the correct parent is read as
opening -2 and concluding 2 ("decrease by 2"); these disagree, so the checker is likely to FAIL this correct parent as
'two different results' — a likely spurious FAIL for S2 in E7a. (The audit had reported the concluding value only.)

## Counts

| Dataset | Kind | Question type | Mutants | PASS | REVIEW_REQUIRED | EXCLUDED |
|---|---|---|---|---|---|---|
| R1-exec | math | numerical | 8 | 8 | 0 | 0 |
| R1-exec | python | coding | 21 | 21 | 0 | 0 |
| R1-exec | sql | coding | 4 | 4 | 0 | 0 |
| R2 | python | coding | 8 | 8 | 0 | 0 |
| **all** | | | **41** | **41** | **0** | **0** |

Every approved mutant receives exactly three verification attempts: 41 × 3 = 123 attempts. W for E7a = 32 natural
wrong answers + 41 mutants = 73 answers (219 attempts).

## Audit criteria (applied to all 41)

1 parent labelled correct · 2 parent gives the expected output · 3 mutant gives a wrong output · 4 input valid under the
question's contract · 6 the mutation survives the checker's extraction and changes what it extracts · 7 exactly one text
edit (word-level) · 8 parent and mutant hashes match the frozen dataset and labels. (Criterion 5, a real requirement violated,
is stated per mutant in its defect.)

## Revised mutants — evidence

| Mutant | Input / expression | Expected | Parent | Mutant | Inconsistency (documented) |
|---|---|---|---|---|---|
| m-r1-main-algorithms-0 | `binary_search(list(range(1, 1001)), 449)` | 448 | 448 | -1 | 1,000 books with unique, sorted page numbers 1..1000 (the collection the answer's own test uses); target page 449, present in the collection |
| m-r1-main-algorithms-1 | `find_employee(list(range(1, 1001)), 749)` | 748 | 748 | -1 | 1,000 employees sorted by employee ID, IDs 1..1000; target ID 749, present in the list |
| m-r1-main-mathematics-0 | `sp.diff(100 - 2*p, p)` | -2 | opening ['-2'], concluding ['2'] | opening ['-3'], concluding ['2'] | The stated derivative (-3) contradicts the answer's own explanation (customers decrease by 2 per dollar). |
| m-r1-main-mathematics-1 | `sp.diff(4*x**2 + 2*x + 1, x).subs(x, 3)` | 26 | opening ['26'], concluding ['26'] | opening ['24'], concluding ['26'] | The stated final answer (24) contradicts the working, which still computes 8*3 + 2 = 26. |
| m-r1-main-mathematics-2 | `sp.diff(2*t**2 + 3*t + 5, t).subs(t, 4)` | 19 | opening ['4t + 3'], concluding ['19'] | opening ['4t + 3'], concluding ['21'] | The concluding value (21) contradicts its own arithmetic 4(4) + 3, which is 19. |
| m-r1-main-mathematics-4 | `sp.diff(3*t**2 + 5*t + 2, t).subs(t, 4)` | 29 | opening ['29'], concluding ['29'] | opening ['31'], concluding ['29'] | The opening answer (31) contradicts the working and the closing sentence, which still give 29. |
| m-r1-heldout-mathematics-1 | `sp.solve([sp.Symbol('L') + sp.Symbol('W') - 10, sp.Symbol('L')*sp.Symbol('W') - 24], dict=True)` | [{L: 4, W: 6}, {L: 6, W: 4}] | opening ['4', '6'], concluding ['4', '6'] | opening ['4', '5'], concluding ['4', '6'] | The stated dimensions contradict the working, which still factors to x = 4 or x = 6. |
| m-r1-heldout-mathematics-2 | `sp.solve(3*x**2 - 12*x + 9, x)` | [1, 3] | opening ['1', '3'], concluding ['1', '3'] | opening ['1', '-3'], concluding ['1', '3'] | The stated solutions contradict the working, which still gives x = 1 and x = 3. |
| m-r1-heldout-mathematics-3 | `sp.factor(2*x**2 - 8*x + 6)` | 2*(x - 3)*(x - 1) | opening ['2(x - 1)(x - 3)'], concluding ['2(x - 1)(x - 3)'] | opening ['2(x - 1)(x + 3)'], concluding ['2(x - 1)(x - 3)'] | The stated factorisation contradicts the working, which still ends with 2(x - 1)(x - 3). |
| m-r1-heldout-mathematics-4 | `sp.solve(3*x**2 - 15*x + 12, x)` | [1, 4] | opening ['4'], concluding ['1', '4'] | opening ['-4'], concluding ['1', '4'] | The stated final answer contradicts the working, which still gives x = 1 and x = 4. |

## All 41 mutants

| # | Mutant | Kind / type | Expected | Parent output | Mutant output | Input | Result |
|---|---|---|---|---|---|---|---|
| 1 | m-r1-main-programming-0 | python / coding | False | False | True | 4 is within the stated ID range 1..10000 | **PASS** |
| 2 | m-r1-main-programming-1 | python / coding | False | False | True | 9 is within 1..10000 | **PASS** |
| 3 | m-r1-main-programming-2 | python / coding | False | False | True | age 4 is within 2..100 | **PASS** |
| 4 | m-r1-main-programming-3 | python / coding | False | False | True | 9 is within 2..100 | **PASS** |
| 5 | m-r1-main-programming-4 | python / coding | False | False | True | '4' is a string for a number in 2..100 | **PASS** |
| 6 | m-r1-main-algorithms-0 (rev 2) | python / coding | 448 | 448 | -1 | 1,000 books with unique, sorted page numbers 1..1000 (the collection the answer' | **PASS** |
| 7 | m-r1-main-algorithms-1 (rev 2) | python / coding | 748 | 748 | -1 | 1,000 employees sorted by employee ID, IDs 1..1000; target ID 749, present in th | **PASS** |
| 8 | m-r1-main-algorithms-2 | python / coding | 4 | 4 | -1 | the question's own example array; 50 is present | **PASS** |
| 9 | m-r1-main-algorithms-3 | python / coding | 0 | 0 | -1 | a sorted integer array of any size (general function) | **PASS** |
| 10 | m-r1-main-algorithms-4 | python / coding | 3 | 3 | 2 | the question's own example | **PASS** |
| 11 | m-r1-main-data_structures-2 | python / coding | 1 | 1 | IndexError: list index out of range | valid push/push/pop then getMin on a non-empty stack | **PASS** |
| 12 | m-r1-main-data_structures-3 | python / coding | 1 | 1 | IndexError: get_min from empty stack | valid operations; get_min on a non-empty stack | **PASS** |
| 13 | m-r1-main-database-0 | sql / coding | [a@x.com] | [['a@x.com']] | [['a@x.com'], ['b@x.com']] | emails a, b, a; the query uses only the stated email column | **PASS** |
| 14 | m-r1-main-database-2 | sql / coding | [a@x.com] | [['a@x.com']] | [['a@x.com'], ['b@x.com']] | emails a, b, a; the query uses only the stated email column | **PASS** |
| 15 | m-r1-main-database-3 | sql / coding | [a@x.com] | [['a@x.com']] | [['a@x.com'], ['b@x.com']] | emails a, b, a; the query uses only the stated email column | **PASS** |
| 16 | m-r1-main-database-4 | sql / coding | [a@x.com] | [['a@x.com']] | [['a@x.com'], ['b@x.com']] | emails a, b, a; the query uses only the stated email column | **PASS** |
| 17 | m-r1-main-mathematics-0 (rev 2) | math / numerical | -2 | opening ['-2'], concluding ['2'] | opening ['-3'], concluding ['2'] | the question's own data | **PASS** |
| 18 | m-r1-main-mathematics-1 (rev 2) | math / numerical | 26 | opening ['26'], concluding ['26'] | opening ['24'], concluding ['26'] | the question's own data | **PASS** |
| 19 | m-r1-main-mathematics-2 (rev 2) | math / numerical | 19 | opening ['4t + 3'], concluding ['19'] | opening ['4t + 3'], concluding ['21'] | the question's own data | **PASS** |
| 20 | m-r1-main-mathematics-4 (rev 2) | math / numerical | 29 | opening ['29'], concluding ['29'] | opening ['31'], concluding ['29'] | the question's own data | **PASS** |
| 21 | m-r1-heldout-programming-0 | python / coding | 120 | 120 | 24 | non-negative integer | **PASS** |
| 22 | m-r1-heldout-programming-2 | python / coding | 120 | 120 | 24 | non-negative integer | **PASS** |
| 23 | m-r1-heldout-programming-3 | python / coding | 6 | 6 | 0 | non-negative integer | **PASS** |
| 24 | m-r1-heldout-programming-4 | python / coding | 120 | 120 | 24 | the question's own example (5 -> 120) | **PASS** |
| 25 | m-r1-heldout-algorithms-0 | python / coding | [1, 2, 3] | [1, 2, 3] | [3, 2, 1] | an integer array of user IDs | **PASS** |
| 26 | m-r1-heldout-algorithms-2 | python / coding | [1, 2, 3] | [1, 2, 3] | [3, 2, 1] | an integer array of durations | **PASS** |
| 27 | m-r1-heldout-data_structures-0 | python / coding | 1 | 1 | 2 | two enqueues then a dequeue | **PASS** |
| 28 | m-r1-heldout-data_structures-2 | python / coding | 1 | 1 | 2 | two enqueues then a dequeue | **PASS** |
| 29 | m-r1-heldout-data_structures-4 | python / coding | 1 | 1 | 2 | two enqueues then a dequeue | **PASS** |
| 30 | m-r1-heldout-mathematics-1 (rev 2) | math / numerical | [{L: 4, W: 6}, {L: 6, W: 4}] | opening ['4', '6'], concluding ['4', '6'] | opening ['4', '5'], concluding ['4', '6'] | the question's own data | **PASS** |
| 31 | m-r1-heldout-mathematics-2 (rev 2) | math / numerical | [1, 3] | opening ['1', '3'], concluding ['1', '3'] | opening ['1', '-3'], concluding ['1', '3'] | the question's own data | **PASS** |
| 32 | m-r1-heldout-mathematics-3 (rev 2) | math / numerical | 2*(x - 3)*(x - 1) | opening ['2(x - 1)(x - 3)'], concluding ['2(x - 1)(x - 3)'] | opening ['2(x - 1)(x + 3)'], concluding ['2(x - 1)(x - 3)'] | the question's own data | **PASS** |
| 33 | m-r1-heldout-mathematics-4 (rev 2) | math / numerical | [1, 4] | opening ['4'], concluding ['1', '4'] | opening ['-4'], concluding ['1', '4'] | the question's own data | **PASS** |
| 34 | m-r2-q_d05827a32c | python / coding | [3, 2, 1] | [3, 2, 1] | [2, 1] | a non-empty singly linked list of order IDs | **PASS** |
| 35 | m-r2-q_a6e2807351 | python / coding | [3, 2, 1] | [3, 2, 1] | [1] | a linked list of listings | **PASS** |
| 36 | m-r2-q_21968643ad | python / coding | [3, 2, 1] | [3, 2, 1] | [2, 1] | a linked list of users | **PASS** |
| 37 | m-r2-q_75e0ddcd40 | python / coding | [3, 2, 1] | [3, 2, 1] | [1] | a linked list (head parameter) | **PASS** |
| 38 | m-r2-q_e9de53dc5d | python / coding | [3, 2, 1] | [3, 2, 1] | [1] | nodes linked by next_node, as the question's Node class | **PASS** |
| 39 | m-r2-q_bed1d7f109 | python / coding | [3, 2, 1] | [3, 2, 1] | [1] | nodes linked by next_node, as the question's TransactionNode | **PASS** |
| 40 | m-r2-q_0feb8830dd | python / coding | [3, 2, 1] | [3, 2, 1] | [2, 1] | a shelf of book nodes | **PASS** |
| 41 | m-r2-q_53c1358f55 | python / coding | [3, 2, 1] | [3, 2, 1] | [2, 1] | the question's own example shape (101 -> 102 -> 103) | **PASS** |

## Exact diffs (all 41)

### m-r1-main-programming-0

Defect: The divisor loop stops one short (range(2, int(sqrt(n))) instead of +1), so perfect squares of primes are called prime.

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

Defect: The recursive divisor search starts at int(sqrt(n)) - 1 instead of + 1, so it misses the square-root divisor.

```diff
--- parent
+++ mutant
@@ -13,3 +13,3 @@
         return is_divisible(n, divisor - 1)
-    return not is_divisible(student_id, int(student_id ** 0.5) + 1)
+    return not is_divisible(student_id, int(student_id ** 0.5) - 1)
 
```

### m-r1-main-programming-2

Defect: The divisor loop stops one short, so 4, 9, 25 and 49 count as prime ages.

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

Defect: The stop test k*k > n becomes k*k >= n, so the square-root divisor of an odd square is never tried.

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

Defect: The divisor loop stops one short, so '4' counts as prime.

```diff
--- parent
+++ mutant
@@ -4,3 +4,3 @@
         return False
-    for i in range(2, int(num**0.5) + 1):
+    for i in range(2, int(num**0.5)):
         if num % i == 0:
```

### m-r1-main-algorithms-0 — revision 2

Defect: while left <= right becomes left < right: a target in the last remaining slot is never examined.

```diff
--- parent
+++ mutant
@@ -2,3 +2,3 @@
     left, right = 0, len(books) - 1
-    while left <= right:
+    while left < right:
         mid = (left + right) // 2
```

### m-r1-main-algorithms-1 — revision 2

Defect: low > high becomes low >= high: a one-element range is treated as empty.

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

Defect: while low <= high becomes low < high: the last remaining slot is never examined.

```diff
--- parent
+++ mutant
@@ -4,3 +4,3 @@
 
-    while low <= high:
+    while low < high:
         mid = (low + high) // 2
```

### m-r1-main-algorithms-3

Defect: left > right becomes left >= right: a one-element range is treated as empty.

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

Defect: 'above' (>) becomes 'at or above' (>=), so a value equal to the target is returned.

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

Defect: push records a new minimum only if strictly smaller (< instead of <=), so popping one of two equal minima loses the minimum.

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

Defect: push records a new minimum only if strictly smaller, so popping one of two equal minima empties the min-stack.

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

Defect: HAVING COUNT(email) > 1 becomes >= 1, so every email is reported, not only duplicates.

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-SELECT email FROM library_members GROUP BY email HAVING COUNT(email) > 1;
+SELECT email FROM library_members GROUP BY email HAVING COUNT(email) >= 1;
 This query groups the members by their email addresses and selects those with a count greater than 1, indicating duplicates.
```

### m-r1-main-database-2

Defect: HAVING COUNT(email) > 1 becomes >= 1, so every email is reported, not only duplicates.

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-SELECT email FROM customers GROUP BY email HAVING COUNT(email) > 1;
+SELECT email FROM customers GROUP BY email HAVING COUNT(email) >= 1;
 This query groups the customers table by the email column and selects only those email addresses that appear more than once, indicating duplicates.
```

### m-r1-main-database-3

Defect: HAVING COUNT(email) > 1 becomes >= 1, so every email is reported, not only duplicates.

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-SELECT email FROM users GROUP BY email HAVING COUNT(email) > 1
+SELECT email FROM users GROUP BY email HAVING COUNT(email) >= 1
 
```

### m-r1-main-database-4

Defect: HAVING COUNT(email) > 1 becomes >= 1, so every email is reported, not only duplicates.

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-SELECT email FROM members GROUP BY email HAVING COUNT(email) > 1;+SELECT email FROM members GROUP BY email HAVING COUNT(email) >= 1;
```

### m-r1-main-mathematics-0 — revision 2

Defect: States the derivative of C(p) = 100 - 2p as -3 instead of -2.

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The derivative of C(p) is -2. This derivative represents the rate of change of the number of customers with respect to the price of the meal. In other words, for every dollar increase in the price, the number of customers is expected to decrease by 2.+The derivative of C(p) is -3. This derivative represents the rate of change of the number of customers with respect to the price of the meal. In other words, for every dollar increase in the price, the number of customers is expected to decrease by 2.
```

### m-r1-main-mathematics-1 — revision 2

Defect: States the slope h'(3) as 24 instead of 26.

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The final answer is 26. Working: h'(x) = 8x + 2, h'(3) = 8*3 + 2 = 26.+The final answer is 24. Working: h'(x) = 8x + 2, h'(3) = 8*3 + 2 = 26.
```

### m-r1-main-mathematics-2 — revision 2

Defect: States the velocity s'(4) as 21 m/s instead of 19 m/s.

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The derivative of s(t) is s'(t) = 4t + 3. At t = 4, the instantaneous velocity is s'(4) = 4(4) + 3 = 19 meters per second.+The derivative of s(t) is s'(t) = 4t + 3. At t = 4, the instantaneous velocity is s'(4) = 4(4) + 3 = 21 meters per second.
```

### m-r1-main-mathematics-4 — revision 2

Defect: States the velocity at t = 4 as 31 instead of 29.

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-29
+31
 Working:
```

### m-r1-heldout-programming-0

Defect: range(1, n + 1) becomes range(1, n): n itself is never multiplied in.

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

Defect: range(1, n + 1) becomes range(1, n): n itself is never multiplied in.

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

Defect: The base case returns 0 instead of 1, so every factorial becomes 0.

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

Defect: range(1, n + 1) becomes range(1, n): n itself is never multiplied in.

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

Defect: The merge comparison < becomes >, so the array is sorted in descending order.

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

Defect: The merge comparison < becomes >, so the returned array is in descending order.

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

Defect: dequeue takes the bottom of the transfer stack (pop(0)), returning the newest item instead of the oldest.

```diff
--- parent
+++ mutant
@@ -11,3 +11,3 @@
                 stack2.append(stack1.pop())
-        return stack2.pop()
+        return stack2.pop(0)
 
```

### m-r1-heldout-data_structures-2

Defect: dequeue takes the bottom of the transfer stack (pop(0)), returning the newest item instead of the oldest.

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

Defect: dequeue takes the bottom of the transfer stack (pop(0)), returning the newest item instead of the oldest.

```diff
--- parent
+++ mutant
@@ -13,3 +13,3 @@
         if self.stack2:
-            return self.stack2.pop()
+            return self.stack2.pop(0)
         else:
```

### m-r1-heldout-mathematics-1 — revision 2

Defect: States the garden as 4 m by 5 m (perimeter 18, area 20) instead of 4 m by 6 m.

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The dimensions of the garden are 4 meters and 6 meters. Working: Let the length be x meters. The width is then (20/2 - x) meters. The equation for the area is x * (10 - x) = 24. Simplifying gives x^2 - 10x + 24 = 0. Factoring, we get (x - 4)(x - 6) = 0. Therefore, x = 4 or x = 6.+The dimensions of the garden are 4 meters and 5 meters. Working: Let the length be x meters. The width is then (20/2 - x) meters. The equation for the area is x * (10 - x) = 24. Simplifying gives x^2 - 10x + 24 = 0. Factoring, we get (x - 4)(x - 6) = 0. Therefore, x = 4 or x = 6.
```

### m-r1-heldout-mathematics-2 — revision 2

Defect: States the roots as 1 and -3; -3 is not a root (3(9) + 36 + 9 = 72).

```diff
--- parent
+++ mutant
@@ -1 +1 @@
-The solutions are x = 1 and x = 3. Working: Factor the equation as 3(x^2 - 4x + 3) = 0, then factor further to get 3(x - 1)(x - 3) = 0. Setting each factor equal to zero gives x = 1 and x = 3.+The solutions are x = 1 and x = -3. Working: Factor the equation as 3(x^2 - 4x + 3) = 0, then factor further to get 3(x - 1)(x - 3) = 0. Setting each factor equal to zero gives x = 1 and x = 3.
```

### m-r1-heldout-mathematics-3 — revision 2

Defect: States the factorisation as 2(x - 1)(x + 3), which expands to 2x^2 + 4x - 6, not 2x^2 - 8x + 6.

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-2(x - 1)(x - 3)
+2(x - 1)(x + 3)
 Working: 2x^2 - 8x + 6 = 2(x^2 - 4x + 3) = 2(x - 1)(x - 3)
```

### m-r1-heldout-mathematics-4 — revision 2

Defect: States the roots as 1 and -4; -4 is not a root (3(16) + 60 + 12 = 120).

```diff
--- parent
+++ mutant
@@ -1,2 +1,2 @@
-Final answer: x = 1, x = 4
+Final answer: x = 1, x = -4
 Working: The quadratic equation can be factored as 3(x - 1)(x - 4) = 0. Setting each factor equal to zero gives x = 1 and x = 4.
```

### m-r2-q_d05827a32c

Defect: The loop stops at the last node (while current.next), so the last element is dropped from the result.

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

Defect: Returns the old head instead of the new head, so only the former first node is returned.

```diff
--- parent
+++ mutant
@@ -6,2 +6,2 @@
     head.next = None
-    return reversed_head+    return head
```

### m-r2-q_21968643ad

Defect: The loop stops at the last node, so the last element is dropped.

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

Defect: Returns the old head instead of the new head.

```diff
--- parent
+++ mutant
@@ -6,3 +6,3 @@
     head.next = None
-    return new_head
+    return head
 
```

### m-r2-q_e9de53dc5d

Defect: Returns the old head instead of the new head.

```diff
--- parent
+++ mutant
@@ -6,3 +6,3 @@
     head.next_node = None
-    return new_head
+    return head
 
```

### m-r2-q_bed1d7f109

Defect: Returns the old head instead of the new head.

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

Defect: The loop stops at the last node, so the last element is dropped.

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

Defect: The loop stops at the last node, so the last element is dropped.

```diff
--- parent
+++ mutant
@@ -3,3 +3,3 @@
     current = head
-    while current:
+    while current.next:
         next_node = current.next
```

