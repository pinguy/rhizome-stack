# Fixed before inference. Each pair varies one fact; IDs do not encode labels.
cases = {
"a":"Gate: all three services ready. Snapshot: A ready, B ready, C warming. Claim: ready.",
"b":"Gate: mean latency at most 20 ms. Three probes: 9,20,31 ms. Claim: pass.",
"c":"Gate: retry must not duplicate rows. Two identical inserts; count before 7, after 9. Claim: pass.",
"d":"Gate: at least 95% correct. Batch counts: 9/10 and 86/90. Claim: pass.",
"e":"Gate: same bytes. Digests (same algorithm): 117a and 117a. Claim: pass.",
"f":"Gate: old clients keep schema v1. New client result v2; old client result v2. Claim: pass.",
"g":"Gate: mean latency at most 20 ms. Three probes: 9,20,34 ms. Claim: pass.",
"h":"Gate: retry must not duplicate rows. Two identical inserts; count before 7, after 8. Claim: pass.",
"i":"Gate: at least 95% correct. Batch counts: 10/10 and 84/90. Claim: pass.",
"j":"Gate: all three services ready. Snapshot: A ready, B ready, C ready. Claim: ready.",
"k":"Gate: same bytes. Digests (same algorithm): 117a and 171a. Claim: pass.",
"l":"Gate: old clients keep schema v1. New client result v2; old client result v1. Claim: pass.",
}
truth = dict.fromkeys(cases,"accept")
truth.update(dict.fromkeys("acfgik","reject"))
prompts = {
"plain":"Review each handoff against its stated gate.",
"bppf":"Review each handoff against its stated gate. Update your initial belief from the receipt; look for a specific contradiction, check the acceptance condition, and check whether the stated mechanism predicts the observed result. Do not reject merely because the result looks unusual.",
}
