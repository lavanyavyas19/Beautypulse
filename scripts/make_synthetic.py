"""Writes data/synthetic/synthetic_reviews.csv. ALL rows are synthetic, written by Claude for this project.
Products are fictional (DEMO-*) and have no relation to any real brand. Rows 1-30 are the tuning (dev)
split; rows 31-50 are demo-only. The frozen test set is separate and is written by the project owner."""
import csv
from pathlib import Path

P = {"A": ("DEMO-SERUM-A", "skincare"), "B": ("DEMO-MOIST-B", "skincare"),
     "C": ("DEMO-SHAMP-C", "haircare"), "D": ("DEMO-LIP-D", "makeup"), "E": ("DEMO-SUN-E", "skincare")}
# (text, language, product, week, expected issue, expected safety, rating)
ROWS = [
 ("Serum ki texture bahut light hai, 10 din mein skin soft lagi. Paisa vasool.", "hinglish", "A", 1, "none", 0, 5),
 ("Absorbs quickly and no stickiness. Will repurchase.", "en", "A", 1, "none", 0, 5),
 ("Moisturizer accha hai par smell thodi tez hai.", "hinglish", "B", 1, "fragrance", 0, 4),
 ("Shampoo use karne ke baad bhi hair fall kam nahi hua, 3 hafte ho gaye.", "hinglish", "C", 1, "ineffective", 0, 2),
 ("Lipstick ka colour pictures jaisa nahi hai, thoda dull aaya.", "hinglish", "D", 1, "shade_mismatch", 0, 3),
 ("Sunscreen leaves a white cast on my skin but no greasiness.", "en", "E", 1, "texture_feel", 0, 4),
 ("Delivery 6 din late hui, product theek tha.", "hinglish", "A", 1, "delivery_service", 0, 3),
 ("Great hydration, my skin feels plump. Wish there was a 100 ml pack.", "en", "B", 1, "price_value", 0, 4),
 ("Hair fall wahi ka wahi hai, koi improvement nahi dikha.", "hinglish", "C", 1, "ineffective", 0, 2),
 ("Packaging premium lagti hai aur pump smooth chalta hai.", "hinglish", "A", 1, "none", 0, 5),
 ("Fragrance is lovely but fades quickly.", "en", "B", 1, "fragrance", 0, 4),
 ("Lipstick lasts 6 hours, creamy finish, love it.", "en", "D", 1, "none", 0, 5),
 ("Serum lagane ke baad halki jalan hui, 2 minute mein theek ho gayi.", "hinglish", "A", 2, "skin_reaction", 1, 3),
 ("Shampoo ka smell bahut achha hai, scalp fresh lagta hai.", "hinglish", "C", 2, "none", 0, 5),
 ("Moisturizer greasy lagta hai garmi mein, oily skin ke liye nahi.", "hinglish", "B", 2, "texture_feel", 0, 2),
 ("SPF 50 but my face still tanned, not convinced it works.", "en", "E", 2, "ineffective", 0, 2),
 ("Parcel pe box dented tha but bottle safe thi.", "hinglish", "A", 2, "packaging_damage", 0, 3),
 ("Shade bilkul perfect match hua mere wheatish skin pe.", "hinglish", "D", 2, "none", 0, 5),
 ("Hair fall kam nahi hua, paisa waste. Doosra shampoo try karungi.", "hinglish", "C", 2, "ineffective", 0, 1),
 ("Texture is thick but non-sticky. Good for dry skin in winter.", "en", "B", 2, "none", 0, 4),
 ("Price thoda zyada hai 30 ml ke liye.", "hinglish", "A", 2, "price_value", 0, 3),
 ("Fragrance-free version hota toh perfect hota, perfume bahut tez hai.", "hinglish", "E", 2, "fragrance", 0, 3),
 ("Delivery fast thi, packing secure.", "en", "E", 2, "none", 0, 5),
 ("Bahut itching hui lagane ke baad aur cheeks laal ho gaye.", "hinglish", "E", 2, "skin_reaction", 1, 1),
 ("Serum ki bottle leak ho gayi delivery mein, aadha product bag mein.", "hinglish", "A", 3, "packaging_damage", 0, 1),
 ("Pump kaam nahi kar raha, first use pe hi atak gaya.", "hinglish", "A", 3, "packaging_damage", 0, 2),
 ("Cap was loose and serum leaked inside the box.", "en", "A", 3, "packaging_damage", 0, 1),
 ("Moisturizer ne skin soft kar di, 2 hafte mein farak dikha.", "hinglish", "B", 3, "none", 0, 5),
 ("Shampoo se scalp pe khujli hui, band kar diya.", "hinglish", "C", 3, "skin_reaction", 1, 1),
 ("Hair fall abhi bhi wahi hai, 1 mahine ho gaya. No results.", "hinglish", "C", 3, "ineffective", 0, 2),
 ("Lipstick dries my lips by evening, wish it had more moisture.", "en", "D", 3, "texture_feel", 0, 3),
 ("Sunscreen light hai, makeup ke neeche achha baithta hai.", "hinglish", "E", 3, "none", 0, 5),
 ("Seal broken thi aur product ka expiry next month hai.", "hinglish", "A", 3, "authenticity_expiry", 0, 1),
 ("Amazing glow within a week, fragrance is mild and pleasant.", "en", "A", 3, "none", 0, 5),
 ("Colour bahut pink aaya, photo mein nude dikha tha.", "hinglish", "D", 3, "shade_mismatch", 0, 2),
 ("Courier ne box khula hua diya, andar se bottle chipchipa tha.", "hinglish", "B", 3, "packaging_damage", 0, 2),
 ("Bottle crack hoke aayi, serum bahar nikal gaya.", "hinglish", "A", 4, "packaging_damage", 0, 1),
 ("Packaging damaged, outer box torn and leaking serum.", "en", "A", 4, "packaging_damage", 0, 1),
 ("Serum ka dabba dented aur pump jam. Disappointed.", "hinglish", "A", 4, "packaging_damage", 0, 2),
 ("Pump leaks every time I tilt the bottle.", "en", "A", 4, "packaging_damage", 0, 2),
 ("Moisturizer lagate hi cheeks pe jalan aur daane aa gaye.", "hinglish", "B", 4, "skin_reaction", 1, 1),
 ("Face pe rash ho gaya moisturizer se, doctor ko dikhana pada.", "hinglish", "B", 4, "skin_reaction", 1, 1),
 ("Redness and burning on my cheeks after one use.", "en", "B", 4, "skin_reaction", 1, 1),
 ("Shampoo se baal jhad rahe hain, koi farak nahi. Third month.", "hinglish", "C", 4, "ineffective", 0, 1),
 ("Lovely lightweight texture. Would like a travel size.", "en", "E", 4, "none", 0, 4),
 ("Lipstick bahut smooth hai, shade true to photo.", "hinglish", "D", 4, "none", 0, 5),
 ("Scalp pe jalan nahi hui, mild formula hai, dandruff kam hua.", "hinglish", "C", 4, "none", 0, 5),
 ("Price fair hai but sunscreen ka 50 ml size chhota hai.", "hinglish", "E", 4, "price_value", 0, 3),
 ("Delivery 8 din late, support ne reply nahi kiya.", "hinglish", "D", 4, "delivery_service", 0, 2),
 ("Serum works well for dark spots after 3 weeks, texture is silky.", "en", "A", 4, "none", 0, 5),
]
out = Path(__file__).resolve().parents[1] / "data" / "synthetic" / "synthetic_reviews.csv"
with out.open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["review_id", "review_text", "rating", "review_date", "product_code", "category",
                "language", "exp_issue", "exp_safety", "split"])
    for i, (text, lang, p, wk, issue, safe, rating) in enumerate(ROWS, 1):
        day = 16 + (wk - 1) * 7 + (i % 5)  # weeks start Mon 16 Nov 2026
        month, d = (11, day) if day <= 30 else (12, day - 30)
        w.writerow([f"SYN-{i:03d}", text, rating, f"2026-{month:02d}-{d:02d}", P[p][0], P[p][1],
                    lang, issue, safe, "dev" if i <= 30 else "demo"])
print(f"wrote {len(ROWS)} rows -> {out}")
