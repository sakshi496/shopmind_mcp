"""
generate_products.py  --  ShopMind AI, Phase 1

Generates exactly 100 fictional products across six categories and writes
them to data/raw/products.csv.

Run from the project root:
    python data/scripts/generate_products.py
"""

import json
import random
import sys
from pathlib import Path
from urllib.parse import quote

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_PATH = PROJECT_ROOT / "data" / "raw" / "products.csv"

# Fixed seed -> the same stock numbers every time the script runs.
random.seed(42)

# Category name -> (SKU prefix, expected product count)
CATEGORIES = {
    "Electronics": ("ELC", 20),
    "Clothing": ("CLT", 20),
    "Home & Kitchen": ("HNK", 15),
    "Beauty & Personal Care": ("BPC", 15),
    "Sports & Fitness": ("SPF", 15),
    "Accessories": ("ACC", 15),
}

# Each product: (name, brand, description, price in INR, specifications dict)
# Stock quantity is assigned separately below.
PRODUCTS = {
    "Electronics": [
        ("SonicWave BassPro Wireless Headphones", "SonicWave",
         "Over-ear Bluetooth headphones with deep bass, soft ear cushions and long battery life for daily commutes.",
         2799, {"type": "Over-ear", "connectivity": "Bluetooth 5.3", "battery_life": "40 hours", "noise_cancellation": "No", "color": "Black"}),
        ("SonicWave AirBuds Lite True Wireless Earbuds", "SonicWave",
         "Compact true wireless earbuds with touch controls and a pocket-sized charging case.",
         1999, {"type": "In-ear", "connectivity": "Bluetooth 5.3", "battery_life": "28 hours with case", "water_resistance": "IPX4", "color": "White"}),
        ("VoltEdge 20000mAh Power Bank", "VoltEdge",
         "High-capacity power bank with fast charging and dual USB output for phones and tablets.",
         1599, {"capacity": "20000mAh", "output": "22.5W fast charge", "ports": "2 x USB-A, 1 x USB-C", "weight": "430 g"}),
        ("NovaTech 55-inch 4K Smart TV", "NovaTech",
         "55-inch Ultra HD smart television with built-in streaming apps and voice remote.",
         38999, {"screen_size": "55 inch", "resolution": "3840 x 2160", "refresh_rate": "60 Hz", "hdmi_ports": "3", "os": "NovaOS Smart"}),
        ("PixelNest 1080p Indoor Security Camera", "PixelNest",
         "Wi-Fi indoor camera with night vision, motion alerts and two-way audio.",
         2499, {"resolution": "1080p Full HD", "field_of_view": "130 degrees", "night_vision": "Up to 10 m", "storage": "microSD up to 128GB"}),
        ("LumiBook Air 14 Laptop", "LumiCore",
         "Thin and light 14-inch laptop for study and office work with a bright display and all-day battery.",
         54999, {"processor": "8-core, 3.2 GHz", "ram": "16GB", "storage": "512GB SSD", "display": "14 inch FHD", "weight": "1.3 kg"}),
        ("TabLeaf 10.4 Android Tablet", "TabLeaf",
         "10.4-inch tablet suited for reading, video streaming and online classes.",
         17999, {"display": "10.4 inch 2K", "ram": "6GB", "storage": "128GB", "battery": "7040mAh", "connectivity": "Wi-Fi + 4G"}),
        ("PulseBand Active Smartwatch", "PulseWear",
         "Smartwatch with heart-rate tracking, sleep monitoring and call notifications.",
         4499, {"display": "1.7 inch AMOLED", "battery_life": "7 days", "water_resistance": "5 ATM", "sensors": "Heart rate, SpO2, accelerometer"}),
        ("BoomBox Mini Bluetooth Speaker", "SonicWave",
         "Portable waterproof speaker with punchy sound and a built-in carry strap.",
         1499, {"output_power": "10W", "battery_life": "12 hours", "water_resistance": "IPX7", "connectivity": "Bluetooth 5.0"}),
        ("StreamStick 4K Media Player", "NovaTech",
         "Plug-in streaming stick that turns any HDMI TV into a smart TV with 4K playback.",
         3299, {"resolution": "4K HDR", "connectivity": "Dual-band Wi-Fi", "remote": "Voice remote included", "storage": "8GB"}),
        ("KeyForge K87 Mechanical Keyboard", "KeyForge",
         "Compact tenkeyless mechanical keyboard with tactile switches and RGB backlighting.",
         3499, {"layout": "87-key TKL", "switch_type": "Tactile Brown", "backlight": "RGB", "connection": "USB-C wired"}),
        ("GlidePoint M2 Wireless Mouse", "GlidePoint",
         "Quiet-click ergonomic wireless mouse with adjustable DPI.",
         899, {"connectivity": "2.4GHz USB receiver", "dpi": "800 / 1200 / 1600", "battery": "1 x AA", "buttons": "6"}),
        ("ViewMax 27-inch QHD Monitor", "ViewMax",
         "27-inch QHD IPS monitor with slim bezels and wide color coverage for work and entertainment.",
         18499, {"screen_size": "27 inch", "resolution": "2560 x 1440", "panel": "IPS", "refresh_rate": "75 Hz", "ports": "HDMI, DisplayPort"}),
        ("ChargeHub 65W GaN Fast Charger", "VoltEdge",
         "Compact GaN wall charger that powers a laptop and a phone at the same time.",
         1999, {"power": "65W", "ports": "2 x USB-C, 1 x USB-A", "technology": "GaN", "protection": "Over-voltage, over-heat"}),
        ("SoundBar Studio 2.1 with Subwoofer", "SonicWave",
         "2.1 channel soundbar with wireless subwoofer for immersive TV audio.",
         7999, {"channels": "2.1", "output_power": "120W", "inputs": "HDMI ARC, Optical, Bluetooth", "subwoofer": "Wireless"}),
        ("SnapLens X4 Action Camera", "SnapLens",
         "Rugged 4K action camera with image stabilization and waterproof housing.",
         6499, {"video": "4K at 30fps", "stabilization": "Electronic", "waterproof": "Up to 30 m with case", "battery": "1350mAh"}),
        ("HomeHub AX1800 Wi-Fi 6 Router", "NetNova",
         "Dual-band Wi-Fi 6 router for stable coverage across a medium-sized home.",
         3999, {"standard": "Wi-Fi 6 (802.11ax)", "speed": "AX1800", "ports": "4 x Gigabit LAN", "coverage": "Up to 1500 sq ft"}),
        ("RiftAudio Pro Gaming Headset", "RiftAudio",
         "Comfortable gaming headset with a detachable noise-cancelling microphone and 7.1 virtual surround.",
         3299, {"type": "Over-ear", "connection": "USB", "microphone": "Detachable", "surround": "7.1 virtual"}),
        ("PrintMate WiFi Inkjet Printer", "PrintMate",
         "All-in-one wireless inkjet printer that prints, scans and copies.",
         8499, {"functions": "Print, scan, copy", "connectivity": "Wi-Fi, USB", "print_speed": "10 ppm black", "paper_size": "A4"}),
        ("LumiHome Color Smart Bulb 4-Pack", "LumiHome",
         "Wi-Fi smart LED bulbs with 16 million colors, controlled from your phone or voice assistant.",
         1799, {"wattage": "9W", "base": "B22", "colors": "16 million", "control": "App and voice assistant", "pack": "4 bulbs"}),
    ],
    "Clothing": [
        ("Urbanweave Men's Cotton Crew T-Shirt", "Urbanweave",
         "Soft everyday crew-neck t-shirt made from breathable combed cotton.",
         599, {"fabric": "100% combed cotton", "fit": "Regular", "sizes": "S to XXL", "care": "Machine wash cold"}),
        ("Urbanweave Women's Linen Summer Shirt", "Urbanweave",
         "Light, airy linen shirt that keeps you cool in hot weather.",
         1299, {"fabric": "Linen blend", "fit": "Relaxed", "sizes": "XS to XL", "care": "Gentle machine wash"}),
        ("DenimCraft Men's Slim Fit Jeans", "DenimCraft",
         "Stretch denim jeans with a slim fit and classic five-pocket styling.",
         1999, {"fabric": "98% cotton, 2% elastane", "fit": "Slim", "sizes": "28 to 38", "wash": "Dark blue"}),
        ("DenimCraft Women's High-Rise Skinny Jeans", "DenimCraft",
         "High-rise skinny jeans with comfortable stretch for all-day wear.",
         2099, {"fabric": "96% cotton, 4% elastane", "fit": "Skinny", "rise": "High", "sizes": "24 to 34"}),
        ("NorthPeak Men's Puffer Jacket", "NorthPeak",
         "Lightweight insulated puffer jacket for cold winter days.",
         3999, {"fill": "Recycled polyester", "closure": "Zip with storm flap", "sizes": "S to XXL", "water_repellent": "Yes"}),
        ("NorthPeak Women's Fleece Hoodie", "NorthPeak",
         "Warm fleece-lined hoodie with a kangaroo pocket and adjustable drawstring.",
         1799, {"fabric": "Cotton-polyester fleece", "fit": "Regular", "sizes": "XS to XL", "care": "Machine wash"}),
        ("Loomora Women's Floral Maxi Dress", "Loomora",
         "Flowy floral maxi dress with a cinched waist, ideal for parties and travel.",
         2299, {"fabric": "Viscose crepe", "length": "Ankle length", "sizes": "XS to XL", "pattern": "Floral print"}),
        ("Loomora Women's Cotton Kurti", "Loomora",
         "Straight-cut cotton kurti with subtle embroidery on the neckline.",
         899, {"fabric": "100% cotton", "sleeve": "Three-quarter", "sizes": "S to XXL", "care": "Hand or machine wash"}),
        ("Stridewell Men's Formal Trousers", "Stridewell",
         "Wrinkle-resistant formal trousers with a tailored fit for office wear.",
         1599, {"fabric": "Poly-viscose blend", "fit": "Slim", "sizes": "28 to 40", "color": "Charcoal grey"}),
        ("Stridewell Men's Oxford Button-Down Shirt", "Stridewell",
         "Classic Oxford shirt with a button-down collar for work and casual outings.",
         1399, {"fabric": "100% cotton oxford", "fit": "Regular", "sizes": "S to XXL", "sleeve": "Full"}),
        ("CozyNest Unisex Thermal Innerwear Set", "CozyNest",
         "Two-piece thermal set that traps heat and stays soft against the skin.",
         999, {"fabric": "Cotton-spandex blend", "pieces": "Top and bottom", "sizes": "S to XL", "use": "Winter base layer"}),
        ("CozyNest Kids' Cotton Pyjama Set", "CozyNest",
         "Comfortable cotton pyjama set with playful prints for children.",
         699, {"fabric": "100% cotton", "age_range": "4 to 12 years", "pieces": "Shirt and pants", "care": "Machine wash"}),
        ("Urbanweave Men's Polo T-Shirt", "Urbanweave",
         "Pique-knit polo with a ribbed collar and a smart-casual look.",
         799, {"fabric": "Cotton pique", "fit": "Regular", "sizes": "S to XXL", "collar": "Ribbed"}),
        ("Loomora Women's Palazzo Pants", "Loomora",
         "Wide-leg palazzo pants with an elasticated waist for relaxed comfort.",
         1099, {"fabric": "Rayon", "fit": "Wide leg", "sizes": "S to XXL", "waist": "Elasticated"}),
        ("NorthPeak Men's Waterproof Rain Jacket", "NorthPeak",
         "Packable rain jacket with taped seams and an adjustable hood.",
         2799, {"fabric": "Nylon, waterproof coating", "seams": "Taped", "sizes": "S to XXL", "packable": "Yes"}),
        ("DenimCraft Men's Chino Shorts", "DenimCraft",
         "Knee-length cotton chino shorts for summer outings.",
         999, {"fabric": "Cotton twill", "fit": "Regular", "sizes": "28 to 38", "length": "Knee"}),
        ("Loomora Women's Wool Blend Cardigan", "Loomora",
         "Soft open-front cardigan with a relaxed knit for layering.",
         1899, {"fabric": "Wool-acrylic blend", "fit": "Relaxed", "sizes": "S to XL", "closure": "Open front"}),
        ("Stridewell Women's Tailored Blazer", "Stridewell",
         "Single-breasted tailored blazer for work and formal events.",
         3499, {"fabric": "Poly-viscose blend", "lining": "Full", "sizes": "XS to XL", "closure": "Single button"}),
        ("CozyNest Men's Lounge Joggers", "CozyNest",
         "Soft jogger pants with a drawstring waist and side pockets.",
         1099, {"fabric": "Cotton fleece", "fit": "Tapered", "sizes": "S to XXL", "pockets": "2 side, 1 back"}),
        ("Urbanweave Unisex Graphic Sweatshirt", "Urbanweave",
         "Oversized crew-neck sweatshirt with a bold graphic print.",
         1499, {"fabric": "Cotton-polyester fleece", "fit": "Oversized", "sizes": "S to XXL", "print": "Screen-printed graphic"}),
    ],
    "Home & Kitchen": [
        ("ChefMate 5-Piece Non-Stick Cookware Set", "ChefMate",
         "Five-piece non-stick cookware set suitable for gas and induction cooktops.",
         3499, {"pieces": "5", "material": "Aluminium with non-stick coating", "induction_compatible": "Yes", "handles": "Heat-resistant"}),
        ("ChefMate 750W Mixer Grinder 3 Jars", "ChefMate",
         "Powerful mixer grinder with three stainless steel jars for grinding, blending and chutneys.",
         3999, {"power": "750W", "jars": "3", "blades": "Stainless steel", "warranty_note": "Motor warranty applies"}),
        ("AeroCook 4L Digital Air Fryer", "AeroCook",
         "Digital air fryer that cooks with little or no oil using rapid air circulation.",
         5999, {"capacity": "4 litres", "power": "1500W", "temperature_range": "80 to 200 C", "presets": "8"}),
        ("HeatWave 20L Solo Microwave Oven", "HeatWave",
         "Compact solo microwave for reheating and defrosting with simple dial controls.",
         5499, {"capacity": "20 litres", "power": "700W", "type": "Solo", "controls": "Mechanical dial"}),
        ("PureFlow 1.8L Electric Kettle", "PureFlow",
         "Stainless steel electric kettle with auto shut-off and boil-dry protection.",
         1199, {"capacity": "1.8 litres", "power": "1500W", "material": "Stainless steel", "safety": "Auto shut-off"}),
        ("BrewBuddy Drip Coffee Maker", "BrewBuddy",
         "Programmable drip coffee maker with a reusable filter and keep-warm plate.",
         2999, {"capacity": "1.2 litres (10 cups)", "power": "900W", "filter": "Reusable", "features": "Programmable timer"}),
        ("SlumberCloud Memory Foam Pillow", "SlumberCloud",
         "Contoured memory foam pillow that supports the neck and relieves pressure.",
         1299, {"material": "Memory foam", "cover": "Washable cotton", "size": "60 x 40 cm", "firmness": "Medium"}),
        ("SlumberCloud Cotton King Bedsheet Set", "SlumberCloud",
         "Soft 220 thread count cotton bedsheet with two matching pillow covers.",
         1499, {"material": "100% cotton", "size": "King (274 x 274 cm)", "thread_count": "220", "includes": "1 sheet, 2 pillow covers"}),
        ("FreshKeep 6-Piece Glass Container Set", "FreshKeep",
         "Airtight borosilicate glass containers for storing and reheating food.",
         1099, {"pieces": "6", "material": "Borosilicate glass", "lid": "Airtight plastic", "microwave_safe": "Yes"}),
        ("SparkClean R5 Robot Vacuum Cleaner", "SparkClean",
         "Smart robot vacuum with mapping, app control and automatic recharging.",
         15999, {"suction": "2500 Pa", "battery": "3200mAh", "runtime": "120 minutes", "control": "App and voice assistant"}),
        ("SparkClean 2000W Steam Iron", "SparkClean",
         "Steam iron with a non-stick soleplate and adjustable steam control.",
         1899, {"power": "2000W", "soleplate": "Non-stick", "water_tank": "300 ml", "features": "Spray and vertical steam"}),
        ("LumaHome LED Desk Lamp", "LumaHome",
         "Dimmable LED desk lamp with adjustable arm and three color modes.",
         899, {"power": "8W", "modes": "3 color temperatures", "dimming": "5 levels", "power_source": "USB adapter"}),
        ("CoolBreeze 45W Tower Fan", "CoolBreeze",
         "Slim oscillating tower fan with remote control and three speed settings.",
         3999, {"power": "45W", "speeds": "3", "oscillation": "Yes", "remote": "Included"}),
        ("PureFlow RO+UV Water Purifier 8L", "PureFlow",
         "Wall-mounted water purifier with RO and UV filtration for safe drinking water.",
         12499, {"capacity": "8 litres", "purification": "RO + UV + TDS control", "flow_rate": "15 L/hour", "mount": "Wall"}),
        ("FreshKeep 3-Tier Stainless Steel Lunch Box", "FreshKeep",
         "Leak-resistant three-tier lunch box with an insulated carry bag.",
         799, {"tiers": "3", "material": "Stainless steel", "capacity": "1.2 litres total", "includes": "Insulated bag"}),
    ],
    "Beauty & Personal Care": [
        ("GlowRoot Vitamin C Face Serum 30ml", "GlowRoot",
         "Brightening serum with 10% vitamin C to even skin tone and add glow.",
         699, {"volume": "30 ml", "skin_type": "All skin types", "key_ingredient": "10% Vitamin C", "use": "Morning or night"}),
        ("GlowRoot Hydrating Moisturiser 50g", "GlowRoot",
         "Lightweight gel-cream moisturiser with hyaluronic acid for 24-hour hydration.",
         449, {"volume": "50 g", "skin_type": "Normal to dry", "key_ingredient": "Hyaluronic acid", "fragrance": "Fragrance-free"}),
        ("GlowRoot SPF 50 Sunscreen Gel 60g", "GlowRoot",
         "Non-greasy broad-spectrum sunscreen gel with no white cast.",
         549, {"volume": "60 g", "spf": "50 PA++++", "finish": "Matte", "skin_type": "All skin types"}),
        ("PureLeaf Neem Face Wash 100ml", "PureLeaf",
         "Purifying neem and tulsi face wash that removes oil and prevents breakouts.",
         249, {"volume": "100 ml", "skin_type": "Oily and acne-prone", "key_ingredient": "Neem, tulsi", "paraben_free": "Yes"}),
        ("PureLeaf Aloe Vera Soothing Gel 200ml", "PureLeaf",
         "Multi-purpose aloe vera gel to soothe and moisturise skin and hair.",
         299, {"volume": "200 ml", "aloe_content": "98%", "use": "Face, body and hair", "paraben_free": "Yes"}),
        ("SilkStrand Argan Oil Shampoo 340ml", "SilkStrand",
         "Nourishing shampoo with argan oil for smooth, frizz-free hair.",
         449, {"volume": "340 ml", "hair_type": "Dry and frizzy", "key_ingredient": "Argan oil", "sulphate_free": "Yes"}),
        ("SilkStrand Keratin Smooth Conditioner 250ml", "SilkStrand",
         "Keratin-enriched conditioner that detangles and adds shine.",
         399, {"volume": "250 ml", "hair_type": "All hair types", "key_ingredient": "Keratin", "use": "After shampoo"}),
        ("StyleVolt Ionic Hair Dryer 1800W", "StyleVolt",
         "Fast-drying ionic hair dryer with cool-shot button and concentrator nozzle.",
         1599, {"power": "1800W", "heat_settings": "3", "technology": "Ionic", "cord_length": "1.8 m"}),
        ("StyleVolt Cordless Beard Trimmer", "StyleVolt",
         "Rechargeable trimmer with 20 length settings and stainless steel blades.",
         1299, {"battery_runtime": "60 minutes", "length_settings": "20", "blades": "Stainless steel", "charging": "USB-C"}),
        ("StyleVolt Ceramic Hair Straightener", "StyleVolt",
         "Ceramic plate straightener with adjustable temperature for smooth styling.",
         1899, {"plates": "Ceramic", "temperature": "Up to 230 C", "heat_up_time": "30 seconds", "auto_shutoff": "Yes"}),
        ("VelvetHue Matte Lipstick - Rose", "VelvetHue",
         "Long-wear matte lipstick in a flattering rose shade.",
         399, {"shade": "Rose", "finish": "Matte", "weight": "4 g", "wear_time": "Up to 8 hours"}),
        ("VelvetHue Waterproof Volume Mascara", "VelvetHue",
         "Smudge-proof mascara that lengthens and adds volume.",
         349, {"color": "Black", "volume": "9 ml", "formula": "Waterproof", "wand": "Curved"}),
        ("VelvetHue 12-Shade Eyeshadow Palette", "VelvetHue",
         "Palette of 12 blendable matte and shimmer shades for day and night looks.",
         799, {"shades": "12", "finish": "Matte and shimmer", "weight": "14 g", "pigmentation": "High"}),
        ("PureLeaf Charcoal Detox Body Wash 250ml", "PureLeaf",
         "Deep-cleansing body wash with activated charcoal and a fresh scent.",
         299, {"volume": "250 ml", "key_ingredient": "Activated charcoal", "skin_type": "All skin types", "fragrance": "Fresh mint"}),
        ("DentaBright Sonic Electric Toothbrush", "DentaBright",
         "Rechargeable sonic toothbrush with three modes and a two-minute timer.",
         1299, {"modes": "3", "battery_life": "30 days", "timer": "2-minute with 30-second pacer", "includes": "2 brush heads"}),
    ],
    "Sports & Fitness": [
        ("FlexCore Anti-Slip Yoga Mat 6mm", "FlexCore",
         "Cushioned non-slip yoga mat with a carry strap for home or studio.",
         899, {"thickness": "6 mm", "length": "183 cm", "material": "TPE", "includes": "Carry strap"}),
        ("FlexCore Resistance Band Set (5 Bands)", "FlexCore",
         "Set of five latex resistance bands for strength training and rehab.",
         699, {"bands": "5 levels", "material": "Natural latex", "includes": "Carry pouch", "use": "Strength and mobility"}),
        ("IronGrip Adjustable Dumbbell Pair 10kg", "IronGrip",
         "Adjustable dumbbell set with chrome handles and secure collars.",
         2499, {"total_weight": "10 kg (2 x 5 kg)", "material": "Cast iron with rubber coating", "handle": "Chrome grip", "adjustable": "Yes"}),
        ("IronGrip Cast Iron Kettlebell 8kg", "IronGrip",
         "Solid cast iron kettlebell with a wide handle for swings and squats.",
         1299, {"weight": "8 kg", "material": "Cast iron", "base": "Flat", "finish": "Powder-coated"}),
        ("AquaSip 1L Insulated Sports Bottle", "AquaSip",
         "Double-wall stainless steel bottle that keeps drinks cold for 24 hours.",
         799, {"capacity": "1 litre", "material": "Stainless steel", "insulation": "Cold 24h, hot 12h", "lid": "Leak-proof"}),
        ("SprintX Men's Running Shoes", "SprintX",
         "Lightweight cushioned running shoes with a breathable mesh upper.",
         2999, {"upper": "Breathable mesh", "sole": "EVA cushioned", "sizes": "UK 6 to 11", "use": "Road running"}),
        ("SprintX Women's Running Shoes", "SprintX",
         "Flexible women's running shoes with extra heel support.",
         2899, {"upper": "Knit mesh", "sole": "EVA cushioned", "sizes": "UK 3 to 8", "use": "Road running"}),
        ("CourtKing Badminton Racquet Pair", "CourtKing",
         "Pair of graphite-composite badminton racquets with covers.",
         1799, {"material": "Graphite composite", "weight": "85 g", "includes": "2 racquets, 2 covers", "string_tension": "Up to 28 lbs"}),
        ("CourtKing Kashmir Willow Cricket Bat", "CourtKing",
         "Full-size Kashmir willow cricket bat for tennis-ball and leather-ball practice.",
         2199, {"wood": "Kashmir willow", "size": "Short handle, full size", "weight": "1.1 kg", "grip": "Rubber"}),
        ("CourtKing Training Football Size 5", "CourtKing",
         "Machine-stitched size 5 football with a durable PU cover.",
         999, {"size": "5", "cover": "PU", "stitching": "Machine-stitched", "use": "Training and recreational play"}),
        ("FlexCore High-Density Foam Roller", "FlexCore",
         "Firm foam roller for post-workout muscle recovery and stretching.",
         699, {"length": "45 cm", "diameter": "14 cm", "material": "EVA foam", "density": "High"}),
        ("IronGrip Doorway Pull-Up Bar", "IronGrip",
         "No-screw doorway pull-up bar with multiple grip positions.",
         1499, {"max_load": "120 kg", "installation": "No screws needed", "grips": "Multiple", "material": "Steel with foam grips"}),
        ("TrailBlaze 40L Trekking Backpack", "TrailBlaze",
         "Water-resistant trekking backpack with padded straps and a rain cover.",
         2499, {"capacity": "40 litres", "material": "Water-resistant polyester", "includes": "Rain cover", "compartments": "Multiple"}),
        ("JumpRight Speed Skipping Rope", "JumpRight",
         "Adjustable speed rope with ball bearings for smooth cardio workouts.",
         349, {"length": "Adjustable up to 3 m", "handle": "Anti-slip", "bearings": "Ball bearing", "use": "Cardio and conditioning"}),
        ("PeakFlex Compression Knee Support", "PeakFlex",
         "Breathable compression knee sleeve that supports joints during exercise.",
         599, {"material": "Nylon-spandex", "sizes": "S, M, L, XL", "fit": "Compression", "sold_as": "Single"}),
    ],
    "Accessories": [
        ("Strapline Men's Leather Wallet", "Strapline",
         "Slim genuine leather bifold wallet with card slots and a coin pocket.",
         999, {"material": "Genuine leather", "card_slots": "6", "compartments": "2 note, 1 coin", "color": "Brown"}),
        ("Strapline Women's Crossbody Sling Bag", "Strapline",
         "Compact crossbody bag with an adjustable strap and zip closure.",
         1799, {"material": "Vegan leather", "closure": "Zip", "strap": "Adjustable", "color": "Tan"}),
        ("Strapline 25L Laptop Backpack", "Strapline",
         "Padded backpack that fits up to 15.6 inch laptops, with a USB charging port.",
         1999, {"capacity": "25 litres", "laptop_size": "Up to 15.6 inch", "material": "Water-resistant polyester", "usb_port": "Yes"}),
        ("Strapline Men's Reversible Leather Belt", "Strapline",
         "Reversible black and brown leather belt with a rotating buckle.",
         799, {"material": "Genuine leather", "width": "35 mm", "buckle": "Rotating metal", "sizes": "30 to 42"}),
        ("ShadeCraft Polarized Aviator Sunglasses", "ShadeCraft",
         "Polarized aviator sunglasses with UV400 protection and a metal frame.",
         1499, {"lens": "Polarized", "uv_protection": "UV400", "frame": "Metal", "style": "Aviator"}),
        ("ShadeCraft Blue-Light Blocking Glasses", "ShadeCraft",
         "Lightweight computer glasses that reduce eye strain from screens.",
         899, {"lens": "Blue-light filter", "frame": "TR90 plastic", "style": "Round", "includes": "Case and cloth"}),
        ("ChronoWrist Men's Analog Watch", "ChronoWrist",
         "Classic analog wristwatch with a stainless steel case and date display.",
         2499, {"movement": "Quartz", "case": "Stainless steel", "water_resistance": "30 m", "strap": "Leather"}),
        ("ChronoWrist Women's Rose Gold Watch", "ChronoWrist",
         "Elegant rose gold watch with a slim mesh strap.",
         2799, {"movement": "Quartz", "case": "Rose gold plated", "water_resistance": "30 m", "strap": "Mesh"}),
        ("WoolWrap Winter Scarf", "WoolWrap",
         "Soft wool-blend scarf with a checked pattern for cold weather.",
         599, {"material": "Wool-acrylic blend", "length": "180 cm", "pattern": "Checked", "care": "Hand wash"}),
        ("WoolWrap Knit Beanie Cap", "WoolWrap",
         "Stretchy knit beanie with a fleece lining.",
         399, {"material": "Acrylic with fleece lining", "size": "Free size", "fit": "Stretch", "color": "Navy"}),
        ("GlimmerCo Silver Pendant Necklace", "GlimmerCo",
         "Minimal sterling silver pendant necklace with an adjustable chain.",
         1299, {"material": "925 sterling silver", "chain_length": "16 to 18 inch", "pendant": "Round", "finish": "Polished"}),
        ("GlimmerCo Stud Earring Set (3 Pairs)", "GlimmerCo",
         "Set of three pairs of hypoallergenic stud earrings in assorted designs.",
         699, {"pairs": "3", "material": "Hypoallergenic stainless steel", "finish": "Gold tone", "closure": "Push back"}),
        ("CarryPro Travel Duffel Bag 45L", "CarryPro",
         "Foldable duffel bag with a shoe compartment for weekend trips.",
         1699, {"capacity": "45 litres", "material": "Tear-resistant polyester", "features": "Shoe compartment, shoulder strap", "foldable": "Yes"}),
        ("ProtectX Shockproof Phone Case", "ProtectX",
         "Slim shockproof phone case with raised edges to protect the screen and camera.",
         499, {"material": "TPU and polycarbonate", "protection": "Drop-tested up to 2 m", "design": "Clear back", "compatibility": "Common 6.1 inch phones"}),
        ("UmbraGuard Compact Folding Umbrella", "UmbraGuard",
         "Windproof folding umbrella with auto open and close.",
         599, {"canopy": "Pongee fabric", "frame": "Fibreglass ribs", "opening": "Auto open/close", "diameter": "95 cm"}),
    ],
}

# A few products are deliberately out of stock or low on stock so that
# stock-availability questions can be tested later.
OUT_OF_STOCK_IDS = {7, 31, 52, 68, 90}
LOW_STOCK_IDS = {4, 15, 22, 41, 57, 63, 79, 84, 96}


def build_products() -> pd.DataFrame:
    rows = []
    product_number = 0

    for category, (prefix, expected_count) in CATEGORIES.items():
        items = PRODUCTS[category]
        if len(items) != expected_count:
            sys.exit(
                f"Category '{category}' has {len(items)} products, "
                f"expected {expected_count}."
            )

        for index, (name, brand, description, price, specs) in enumerate(items, start=1):
            product_number += 1

            if product_number in OUT_OF_STOCK_IDS:
                stock = 0
            elif product_number in LOW_STOCK_IDS:
                stock = random.randint(1, 5)
            else:
                stock = random.randint(15, 250)

            rows.append(
                {
                    "product_id": f"PRD-{product_number:03d}",
                    "sku": f"{prefix}-{index:04d}",
                    "product_name": name,
                    "brand": brand,
                    "category": category,
                    "description": description,
                    "price": float(price),
                    "stock_quantity": stock,
                    "specifications": json.dumps(specs, ensure_ascii=False),
                    "image_url": f"https://placehold.co/400x400/png?text={quote(name)}",
                    "is_active": True,
                }
            )

    return pd.DataFrame(rows)


def main() -> None:
    df = build_products()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUTPUT_PATH, index=False, encoding="utf-8")

    print(f"Generated {len(df)} products -> {OUTPUT_PATH}")
    print("\nProducts per category:")
    print(df["category"].value_counts().reindex(list(CATEGORIES)).to_string())


if __name__ == "__main__":
    main()
