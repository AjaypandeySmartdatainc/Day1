"""Demo data for the mock backend. All names and figures are fictional.

Replace this module (or the services that read it) with your real systems.
Prices are in paise (1 rupee = 100 paise) so totals never hit float rounding.
"""

# Weekdays: Monday = 0 ... Sunday = 6.
DOCTORS = [
    # doctor_id, name, department, qualification, experience_years, languages,
    # fee (rupees), working days, start, end, break_start, break_end
    ("DOC-GEN-01", "Dr. Ananya Rao", "General Medicine", "MBBS, MD (Internal Medicine)", 14, "English, Hindi, Kannada", 500, "0,1,2,3,4,5", "09:00", "17:00", "13:00", "14:00"),
    ("DOC-GEN-02", "Dr. Vikram Shah", "General Medicine", "MBBS, DNB (Family Medicine)", 9, "English, Hindi, Gujarati", 450, "0,1,2,3,4", "10:00", "18:00", "13:30", "14:30"),
    ("DOC-DEN-01", "Dr. Meera Kulkarni", "Dentistry", "BDS, MDS (Conservative Dentistry)", 11, "English, Hindi, Marathi", 600, "0,1,2,3,4,5", "09:00", "17:00", "13:00", "14:00"),
    ("DOC-DEN-02", "Dr. Arjun Nair", "Dentistry", "BDS, MDS (Orthodontics)", 7, "English, Malayalam, Hindi", 700, "1,3,5", "11:00", "19:00", "14:00", "15:00"),
    ("DOC-DER-01", "Dr. Kavita Menon", "Dermatology", "MBBS, MD (Dermatology)", 12, "English, Hindi, Tamil", 800, "0,2,4", "10:00", "16:00", "13:00", "13:30"),
    ("DOC-PED-01", "Dr. Rohan Desai", "Pediatrics", "MBBS, MD (Pediatrics)", 10, "English, Hindi, Marathi", 600, "0,1,2,3,4,5", "09:00", "15:00", "12:30", "13:00"),
    ("DOC-CAR-01", "Dr. Sanjay Iyer", "Cardiology", "MBBS, MD, DM (Cardiology)", 18, "English, Hindi, Tamil", 1200, "0,1,3,4", "10:00", "14:00", None, None),
    ("DOC-ORT-01", "Dr. Neha Joshi", "Orthopedics", "MBBS, MS (Orthopaedics)", 13, "English, Hindi", 900, "0,1,2,3,4", "14:00", "19:00", None, None),
    ("DOC-ENT-01", "Dr. Farhan Qureshi", "ENT", "MBBS, MS (ENT)", 8, "English, Hindi, Urdu", 700, "2,3,5", "09:00", "13:00", None, None),
]

# Lower-case words customers use, mapped to the department name the clinic uses.
DEPARTMENT_ALIASES = {
    "General Medicine": ["general medicine", "general", "general physician", "physician", "gp",
                         "checkup", "check-up", "health checkup", "general checkup", "family medicine"],
    "Dentistry": ["dentistry", "dental", "dentist", "teeth", "tooth", "dental checkup"],
    "Dermatology": ["dermatology", "dermatologist", "skin", "skin doctor"],
    "Pediatrics": ["pediatrics", "paediatrics", "pediatrician", "paediatrician", "child", "children", "kids", "child specialist"],
    "Cardiology": ["cardiology", "cardiologist", "heart", "heart specialist"],
    "Orthopedics": ["orthopedics", "orthopaedics", "orthopedic", "orthopaedic", "ortho", "bone", "bones", "joint", "joints"],
    "ENT": ["ent", "ear nose throat", "ear, nose and throat", "otolaryngology", "ear", "nose", "throat"],
}

PRODUCTS = [
    # product_id, name, category, description, unit price (paise), max per order
    ("FL-ROSE", "Rose", "stem", "Long-stem fresh roses, sold per stem", 4000, 200),
    ("FL-LILY", "Lily", "stem", "Oriental lilies, sold per stem", 9000, 100),
    ("FL-TULIP", "Tulip", "stem", "Imported tulips, sold per stem", 12000, 100),
    ("FL-ORCHID", "Orchid", "stem", "Cymbidium orchid stems", 15000, 50),
    ("FL-SUNFLOWER", "Sunflower", "stem", "Fresh sunflowers, sold per stem", 7000, 100),
    ("FL-CARNATION", "Carnation", "stem", "Carnations, sold per stem", 3000, 200),
    ("BQ-ROSE12", "Classic Rose Bouquet", "bouquet", "12 roses, wrapped, with greenery", 89900, 20),
    ("BQ-SEASONAL", "Seasonal Mixed Bouquet", "bouquet", "Florist's choice of seasonal flowers", 119900, 20),
    ("BQ-LILYROSE", "Lily & Rose Elegance", "bouquet", "Lilies and roses in a hand-tied bouquet", 149900, 20),
    ("BQ-SUNSHINE", "Sunflower Sunshine Bouquet", "bouquet", "6 sunflowers with seasonal fillers", 99900, 20),
]

STOCK = [
    # product_id, color, quantity on hand
    ("FL-ROSE", "red", 150), ("FL-ROSE", "white", 80), ("FL-ROSE", "pink", 60), ("FL-ROSE", "yellow", 40),
    ("FL-LILY", "white", 50), ("FL-LILY", "pink", 30),
    ("FL-TULIP", "red", 20), ("FL-TULIP", "yellow", 0), ("FL-TULIP", "pink", 15), ("FL-TULIP", "white", 10),
    ("FL-ORCHID", "purple", 25), ("FL-ORCHID", "white", 12),
    ("FL-SUNFLOWER", "yellow", 40),
    ("FL-CARNATION", "red", 100), ("FL-CARNATION", "pink", 100), ("FL-CARNATION", "white", 60),
    ("BQ-ROSE12", "red", 15), ("BQ-ROSE12", "pink", 8), ("BQ-ROSE12", "mixed", 5),
    ("BQ-SEASONAL", "mixed", 10),
    ("BQ-LILYROSE", "white", 6), ("BQ-LILYROSE", "pink", 6),
    ("BQ-SUNSHINE", "yellow", 0),
]

DELIVERY_ZONES = [
    # city, delivery charge (paise)
    ("Mumbai", 9900), ("Navi Mumbai", 14900), ("Thane", 14900), ("Pune", 19900),
    ("Bengaluru", 19900), ("Delhi", 19900), ("Hyderabad", 19900),
]

CITY_ALIASES = {"bombay": "Mumbai", "bangalore": "Bengaluru", "new delhi": "Delhi"}
