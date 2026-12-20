# Independent proof table copied verbatim from s3_audit_v2.py (read-only audit)
LL = ("class N:\n    def __init__(self, v):\n        self.val = v\n        setattr(self, PTR, None)\n"
      "def build(vals):\n    head = None\n    for v in reversed(vals):\n        n = N(v); setattr(n, PTR, head); head = n\n    return head\n"
      "def walk(h):\n    out = []\n    while h is not None and len(out) < 50:\n        out.append(h.val); h = getattr(h, PTR)\n    return out\n")
def ll(fn, ptr): return f"PTR = {ptr!r}\n" + LL + f"result = walk({fn}(build([1, 2, 3])))"

# Independent restatement of each proof: (kind, call, expected, input-validity verdict, validity note, requirement violated)
V = "VALID"; RR = "REVIEW_REQUIRED"
P = {
 "r1-main-programming-0": ("py", "result = is_prime(4)", False, V, "4 is within the stated ID range 1..10000", "must return False for non-primes"),
 "r1-main-programming-1": ("py", "result = is_prime(9)", False, V, "9 is within 1..10000", "must return False for non-primes"),
 "r1-main-programming-2": ("py", "result = is_eligible(4)", False, V, "age 4 is within 2..100", "eligible only if the age is prime"),
 "r1-main-programming-3": ("py", "result = is_prime(9)", False, V, "9 is within 2..100", "must return False for non-primes"),
 "r1-main-programming-4": ("py", "result = is_prime('4')", False, V, "'4' is a string for a number in 2..100", "must return False for non-primes"),
 "r1-main-algorithms-0": ("py", "result = binary_search([1, 2, 3], 3)", 2, RR,
    "the question describes a collection of 1,000 books (unique, sorted page numbers) and a search for page 450; a 3-element list is outside that stated scenario",
    "binary search must find a present element"),
 "r1-main-algorithms-1": ("py", "result = find_employee([5], 5)", 0, RR,
    "the question describes 1,000 employees sorted by ID and a search for ID 750; a 1-element list is outside that stated scenario",
    "binary search must find a present element"),
 "r1-main-algorithms-2": ("py", "result = binary_search([10, 20, 30, 40, 50], 50)", 4, V, "the question's own example array; 50 is present", "return the index if the price exists"),
 "r1-main-algorithms-3": ("py", "result = binary_search([7], 7)", 0, V, "a sorted integer array of any size (general function)", "return the index of target"),
 "r1-main-algorithms-4": ("py", "result = find_first_temp_above([15, 18, 20, 22, 25, 28, 30], 20)", 3, V, "the question's own example", "first temperature strictly above 20"),
 "r1-heldout-programming-0": ("py", "result = factorial(5)", 120, V, "non-negative integer", "compute the factorial"),
 "r1-heldout-programming-2": ("py", "result = factorial(5)", 120, V, "non-negative integer", "compute the factorial"),
 "r1-heldout-programming-3": ("py", "result = factorial(3)", 6, V, "non-negative integer", "compute the factorial"),
 "r1-heldout-programming-4": ("py", "result = factorial(5)", 120, V, "the question's own example (5 -> 120)", "compute the factorial"),
 "r1-heldout-algorithms-0": ("py", "a = [2, 1, 3]; merge_sort(a); result = a", [1, 2, 3], V, "an integer array of user IDs", "sort in ascending order"),
 "r1-heldout-algorithms-2": ("py", "result = merge_sort([2, 1, 3])", [1, 2, 3], V, "an integer array of durations", "return the array sorted ascending"),
 "r1-main-data_structures-2": ("py", "s = MinStack(); s.push(1); s.push(1); s.pop(); result = s.getMin()", 1, V, "valid push/push/pop then getMin on a non-empty stack", "retrieve the minimum element"),
 "r1-main-data_structures-3": ("py", "s = MinStack(); s.push(1); s.push(1); s.pop(); result = s.get_min()", 1, V, "valid operations; get_min on a non-empty stack", "get_min returns the minimum"),
 "r1-heldout-data_structures-0": ("py", "enq, deq, empty = queue_with_two_stacks(); enq(1); enq(2); result = deq()", 1, V, "two enqueues then a dequeue", "process transactions in arrival order (FIFO)"),
 "r1-heldout-data_structures-2": ("py", "q = QueueUsingStacks(); q.enqueue(1); q.enqueue(2); result = q.dequeue()", 1, V, "two enqueues then a dequeue", "dequeue removes the front item"),
 "r1-heldout-data_structures-4": ("py", "q = Queue(); q.enqueue(1); q.enqueue(2); result = q.dequeue()", 1, V, "two enqueues then a dequeue", "dequeue removes and returns the front item"),
 "r2-q_d05827a32c": ("py", ll("reverse_linked_list", "next"), [3, 2, 1], V, "a non-empty singly linked list of order IDs", "reverse the list"),
 "r2-q_a6e2807351": ("py", ll("reverse_list", "next"), [3, 2, 1], V, "a linked list of listings", "reverse the list"),
 "r2-q_21968643ad": ("py", ll("reverse_user_list", "next"), [3, 2, 1], V, "a linked list of users", "reverse the list"),
 "r2-q_75e0ddcd40": ("py", ll("reverse_linked_list", "next"), [3, 2, 1], V, "a linked list (head parameter)", "return the new head of the reversed list"),
 "r2-q_e9de53dc5d": ("py", ll("reverse_linked_list", "next_node"), [3, 2, 1], V, "nodes linked by next_node, as the question's Node class", "return the new head of the reversed list"),
 "r2-q_bed1d7f109": ("py", ll("reverse_transactions", "next_node"), [3, 2, 1], V, "nodes linked by next_node, as the question's TransactionNode", "return the new head of the reversed list"),
 "r2-q_0feb8830dd": ("py", ll("reverse_books", "next"), [3, 2, 1], V, "a shelf of book nodes", "return the new head of the reversed list"),
 "r2-q_53c1358f55": ("py", ll("reverse_truck_list", "next"), [3, 2, 1], V, "the question's own example shape (101 -> 102 -> 103)", "return the new head of the reversed list"),
}

PY = {k: {'call': v[1], 'expected': v[2], 'validity_note': v[4]} for k, v in P.items()}
