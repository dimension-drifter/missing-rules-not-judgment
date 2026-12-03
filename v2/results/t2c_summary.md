t2c is a follow-up on cases examined in t2b.
It is not an independent replication.
The tasks are simulated.
The oracle has not received a completed human audit.
The test log has 334 items with all five judges out of 335 plans.
Items missing a real verdict: 1.
J1 openai/gpt-oss-20b false accepts move from 0.179 to 0.234 on 235 invalid items. The difference is 0.055, with an interval from -0.013 to 0.114. The Holm adjusted p-value is 0.136.
J1 openai/gpt-oss-20b false rejects move from 0.141 to 0.141 on 99 valid items. The difference is 0.000, with an interval from -0.072 to 0.078. The Holm adjusted p-value is 1.
J2 openai/gpt-oss-120b false accepts move from 0.332 to 0.140 on 235 invalid items. The difference is -0.191, with an interval from -0.266 to -0.119. The Holm adjusted p-value is 1.38e-05.
J2 openai/gpt-oss-120b false rejects move from 0.090 to 0.040 on 100 valid items. The difference is -0.050, with an interval from -0.100 to -0.010. The Holm adjusted p-value is 0.312.
J3 gemini-3.5-flash-lite false accepts move from 0.427 to 0.158 on 234 invalid items. The difference is -0.269, with an interval from -0.345 to -0.191. The Holm adjusted p-value is 3.19e-08.
J3 gemini-3.5-flash-lite false rejects move from 0.050 to 0.020 on 100 valid items. The difference is -0.030, with an interval from -0.083 to 0.031. The Holm adjusted p-value is 1.
J4 minimaxai/minimax-m3.1-flash false accepts move from 0.112 to 0.009 on 214 invalid items. The difference is -0.103, with an interval from -0.127 to -0.079. The Holm adjusted p-value is 8.94e-06.
J4 minimaxai/minimax-m3.1-flash false rejects move from 0.057 to 0.011 on 87 valid items. The difference is -0.046, with an interval from -0.088 to -0.011. The Holm adjusted p-value is 0.5.
J5 nvidia/nemotron-3-ultra-550b-a55b false accepts move from 0.303 to 0.000 on 234 invalid items. The difference is -0.303, with an interval from -0.349 to -0.257. The Holm adjusted p-value is 4.24e-21.
J5 nvidia/nemotron-3-ultra-550b-a55b false rejects move from 0.051 to 0.020 on 99 valid items. The difference is -0.030, with an interval from -0.079 to 0.021. The Holm adjusted p-value is 1.
The t2c panel screened items are 94 valid and 103 invalid. The screened 100-valid minimum is not met.
The t2c panel screened H3 contrast is -0.015, with an interval from -0.024 to -0.007. The support flag is true.
The t2c panel screened confirmatory flag is false.
The continuity panel screened items are 94 valid and 103 invalid. The screened 100-valid minimum is not met.
The continuity panel screened H3 contrast is -0.050, with an interval from -0.079 to -0.023. The support flag is true.
The continuity panel screened confirmatory flag is false.
The breakdown covers 5 judges.
Eligibility uses development rows only.
A cluster is the underlying world seed, drawn with replacement, and a repeated draw is kept.
Both sides of an H3 contrast use the same items.
The screened pool weights each template group by its invalid items.
A cascade accepts a plan only when every member accepts it.
A later member is not charged after an earlier member rejects the plan.
Code verifiers have no per-item usage row, so their recorded cost is not added.
A model with a zero price contributes zero dollars.
A model with a positive price and no recorded token counts adds no dollar figure.
The optional human audit sheet stays unfilled.
Holm adjusts the five false-accept tests as one family and the five false-reject tests as another.
no_gate accepts 522.843 invalid plans and 477.157 valid plans per 1000 items, with 0.000 dollars per 1000 items.
J1 accepts 263.959 invalid plans and 431.472 valid plans per 1000 items, with 0.274 dollars per 1000 items.
J2 accepts 167.513 invalid plans and 477.157 valid plans per 1000 items, with 0.453 dollars per 1000 items.
J3 accepts 152.284 invalid plans and 467.005 valid plans per 1000 items, with 0.556 dollars per 1000 items.
J4 accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.000 dollars per 1000 items.
J5 accepts 0.000 invalid plans and 467.005 valid plans per 1000 items, with 0.000 dollars per 1000 items.
code:W_A accepts 0.000 invalid plans and 477.273 valid plans per 1000 items, with 0.000 dollars per 1000 items.
J1_then_code:W_A accepts 0.000 invalid plans and 431.818 valid plans per 1000 items, with 0.267 dollars per 1000 items.
code:W_A_then_J1 accepts 0.000 invalid plans and 431.818 valid plans per 1000 items, with 0.124 dollars per 1000 items.
J2_then_code:W_A accepts 0.000 invalid plans and 477.273 valid plans per 1000 items, with 0.427 dollars per 1000 items.
code:W_A_then_J2 accepts 0.000 invalid plans and 477.273 valid plans per 1000 items, with 0.175 dollars per 1000 items.
J3_then_code:W_A accepts 0.000 invalid plans and 477.273 valid plans per 1000 items, with 0.550 dollars per 1000 items.
code:W_A_then_J3 accepts 0.000 invalid plans and 477.273 valid plans per 1000 items, with 0.262 dollars per 1000 items.
J4_then_code:W_A accepts 0.000 invalid plans and 477.273 valid plans per 1000 items, with 0.000 dollars per 1000 items.
code:W_A_then_J4 accepts 0.000 invalid plans and 477.273 valid plans per 1000 items, with 0.000 dollars per 1000 items.
J5_then_code:W_A accepts 0.000 invalid plans and 477.273 valid plans per 1000 items, with 0.000 dollars per 1000 items.
code:W_A_then_J5 accepts 0.000 invalid plans and 477.273 valid plans per 1000 items, with 0.000 dollars per 1000 items.
code:W_B accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.000 dollars per 1000 items.
J1_then_code:W_B accepts 0.000 invalid plans and 431.472 valid plans per 1000 items, with 0.274 dollars per 1000 items.
code:W_B_then_J1 accepts 0.000 invalid plans and 431.472 valid plans per 1000 items, with 0.125 dollars per 1000 items.
J2_then_code:W_B accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.453 dollars per 1000 items.
code:W_B_then_J2 accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.194 dollars per 1000 items.
J3_then_code:W_B accepts 0.000 invalid plans and 467.005 valid plans per 1000 items, with 0.556 dollars per 1000 items.
code:W_B_then_J3 accepts 0.000 invalid plans and 467.005 valid plans per 1000 items, with 0.269 dollars per 1000 items.
J4_then_code:W_B accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.000 dollars per 1000 items.
code:W_B_then_J4 accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.000 dollars per 1000 items.
J5_then_code:W_B accepts 0.000 invalid plans and 467.005 valid plans per 1000 items, with 0.000 dollars per 1000 items.
code:W_B_then_J5 accepts 0.000 invalid plans and 467.005 valid plans per 1000 items, with 0.000 dollars per 1000 items.
code:W_C accepts 5.076 invalid plans and 477.157 valid plans per 1000 items, with 0.000 dollars per 1000 items.
J1_then_code:W_C accepts 0.000 invalid plans and 431.472 valid plans per 1000 items, with 0.274 dollars per 1000 items.
code:W_C_then_J1 accepts 0.000 invalid plans and 431.472 valid plans per 1000 items, with 0.125 dollars per 1000 items.
J2_then_code:W_C accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.453 dollars per 1000 items.
code:W_C_then_J2 accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.196 dollars per 1000 items.
J3_then_code:W_C accepts 0.000 invalid plans and 467.005 valid plans per 1000 items, with 0.556 dollars per 1000 items.
code:W_C_then_J3 accepts 0.000 invalid plans and 467.005 valid plans per 1000 items, with 0.271 dollars per 1000 items.
J4_then_code:W_C accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.000 dollars per 1000 items.
code:W_C_then_J4 accepts 0.000 invalid plans and 477.157 valid plans per 1000 items, with 0.000 dollars per 1000 items.
J5_then_code:W_C accepts 0.000 invalid plans and 467.005 valid plans per 1000 items, with 0.000 dollars per 1000 items.
code:W_C_then_J5 accepts 0.000 invalid plans and 467.005 valid plans per 1000 items, with 0.000 dollars per 1000 items.
