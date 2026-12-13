"""
Module thu thập dữ liệu tin tuyển dụng IT đa nguồn (TopCV, VietnamWorks, TopDev,
CareerViet, Glints, 123job, Timviec365) và chuẩn hóa về đúng 13 cột Schema:
job_role, job_level, location, company_name, company_size, experience_years,
tech_stack, salary_min, salary_max, salary_mean, posted_date, script_date, job_url.
"""

import argparse
import csv
import json
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

try:
    import requests
    from bs4 import BeautifulSoup
    HAS_HTTP_DEPS = True
except ImportError:
    HAS_HTTP_DEPS = False

IMPORT_ERROR_MSG = ""
try:
    from bs4 import BeautifulSoup
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    HAS_SELENIUM = True
except ImportError as exc:
    HAS_SELENIUM = False
    IMPORT_ERROR_MSG = str(exc)

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s - %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ==============================================================================
# CẤU HÌNH & SCHEMA CHUẨN
# ==============================================================================
RAW_DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "raw"))
USD_TO_MILLION_VND = 25.4
SCHEMA_COLUMNS = [
    "job_role", "job_level", "location", "company_name", "company_size",
    "experience_years", "tech_stack", "salary_min", "salary_max", "salary_mean",
    "posted_date", "script_date", "job_url",
]
HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
SEARCH_QUERIES = [
    (
        "IT - Công nghệ Thông tin",
        "https://www.topcv.vn/tim-viec-lam-cong-nghe-thong-tin-cr257?type_keyword=1&sba=1&category_family=r257",
    ),
]

IT_TITLE_HINT_RE = re.compile(
    r"\b(?:developer|dev|engineer|software|backend|back-end|frontend|front-end|fullstack|"
    r"full-stack|devops|sre|tester|qa|qc|kiểm thử|data|ai|machine learning|python|java|"
    r"golang|php|react|vue|angular|flutter|android|ios|mobile|cloud|aws|azure|security|"
    r"pentest|dba|database|scrum|erp|sap|system|network|it|cntt|c#|c\+\+|\.net|node|"
    r"embedded|firmware|blockchain|architect|lập trình|phần mềm|dữ liệu)\b",
    re.IGNORECASE,
)

# ==============================================================================
# TỪ ĐIỂN CHUẨN HÓA KỸ NĂNG, CHỨC DANH & ĐỊA ĐIỂM (63 TỈNH/THÀNH PHỐ)
# ==============================================================================
_CANONICAL_SKILL_ALIASES: Dict[str, Tuple[str, ...]] = {
    "Python": ("python", "py"),
    "Java": ("java", "core java", "collections", "multithreading"),
    "JavaScript": ("javascript", "js"),
    "TypeScript": ("typescript", "ts"),
    "C++": ("c++", "cpp"),
    "C#": ("c#", "csharp", "c sharp"),
    ".NET": (".net", "dotnet", "asp.net", ".net core", "asp.net core"),
    "PHP": ("php",),
    "Golang": ("golang", "go"),
    "Ruby": ("ruby",),
    "Rust": ("rust",),
    "Swift": ("swift",),
    "Kotlin": ("kotlin",),
    "Dart": ("dart",),
    "Scala": ("scala",),
    "R": ("r",),
    "HTML/CSS": ("html", "html5", "css", "css3", "html/css"),
    "ReactJS": ("react", "reactjs", "react.js"),
    "VueJS": ("vue", "vuejs", "vue.js"),
    "Angular": ("angular", "angularjs"),
    "NextJS": ("nextjs", "next.js"),
    "NuxtJS": ("nuxtjs", "nuxt.js"),
    "Svelte": ("svelte",),
    "TailwindCSS": ("tailwind", "tailwindcss", "tailwind css"),
    "Bootstrap": ("bootstrap",),
    "jQuery": ("jquery",),
    "Redux": ("redux",),
    "Flutter": ("flutter",),
    "React Native": ("react native",),
    "Jetpack Compose": ("jetpack compose", "compose"),
    "Android": ("android",),
    "iOS": ("ios",),
    "SwiftUI": ("swiftui",),
    "Unity": ("unity",),
    "Unreal Engine": ("unreal", "unreal engine"),
    "Cocos Creator": ("cocos", "cocos creator"),
    "NodeJS": ("nodejs", "node.js", "node"),
    "Express": ("express", "expressjs", "express.js"),
    "NestJS": ("nestjs", "nest.js"),
    "Spring Boot": ("spring", "spring boot", "springboot", "spring framework", "spring mvc", "spring data"),
    "MyBatis": ("mybatis",),
    "JPA/Hibernate": ("jpa", "hibernate"),
    "JDBC": ("jdbc",),
    "Django": ("django",),
    "FastAPI": ("fastapi",),
    "Flask": ("flask",),
    "Laravel": ("laravel",),
    "Ruby on Rails": ("ruby on rails", "rails"),
    "SQL": ("sql",),
    "MySQL": ("mysql",),
    "PostgreSQL": ("postgresql", "postgres"),
    "MongoDB": ("mongodb", "mongo"),
    "Redis": ("redis",),
    "Elasticsearch": ("elasticsearch",),
    "Oracle": ("oracle",),
    "SQL Server": ("sql server", "mssql"),
    "MariaDB": ("mariadb",),
    "SQLite": ("sqlite",),
    "Firebase": ("firebase",),
    "Kafka": ("kafka", "apache kafka"),
    "RabbitMQ": ("rabbitmq",),
    "Docker": ("docker",),
    "Kubernetes": ("kubernetes", "k8s"),
    "AWS": ("aws", "amazon web services"),
    "Azure": ("azure",),
    "GCP": ("gcp", "google cloud"),
    "CI/CD": ("ci/cd", "cicd"),
    "Linux": ("linux",),
    "Git": ("git", "github", "gitlab"),
    "Jenkins": ("jenkins",),
    "Terraform": ("terraform",),
    "Ansible": ("ansible",),
    "Nginx": ("nginx",),
    "RESTful API": ("rest", "restful", "rest api", "restful api", "restful apis"),
    "SOAP API": ("soap", "soap api"),
    "GraphQL": ("graphql",),
    "gRPC": ("grpc",),
    "WebSocket": ("websocket", "websockets"),
    "Microservices": ("microservices", "microservice"),
    "OOP": ("oop",),
    "Design Patterns": ("design patterns",),
    "MVC": ("mvc",),
    "Unit Testing": ("unit test", "unit testing"),
    "Integration Testing": ("integration test", "integration testing"),
    "Automation Testing": ("automation test", "automation testing"),
    "Manual Testing": ("manual test",),
    "Selenium": ("selenium",),
    "JMeter": ("jmeter",),
    "Postman": ("postman",),
    "Cypress": ("cypress",),
    "Machine Learning": ("machine learning",),
    "Deep Learning": ("deep learning",),
    "PyTorch": ("pytorch",),
    "TensorFlow": ("tensorflow",),
    "LLM": ("llm",),
    "NLP": ("nlp",),
    "Computer Vision": ("computer vision",),
    "Power BI": ("power bi",),
    "Tableau": ("tableau",),
    "Spark": ("spark",),
    "Hadoop": ("hadoop",),
    "Agile/Scrum": ("agile", "scrum"),
    "Jira": ("jira",),
    "Figma": ("figma",),
    "SAP": ("sap",),
    "SAP ABAP": ("sap abap", "abap", "abap classic", "abap for cloud"),
    "SAP BTP": ("sap btp",),
    "SAP HANA": ("sap hana",),
    "Solidity": ("solidity",),
    "Web3": ("web3",),
    "Blockchain": ("blockchain",),
    "Smart Contract": ("smart contract",),
    "Shadcn UI": ("shadcn",),
    "Radix UI": ("radix ui",),
    "Zustand": ("zustand",),
    "MobX": ("mobx",),
    "Pinia": ("pinia",),
    "Vite": ("vite",),
    "Webpack": ("webpack",),
    "Qt Framework": ("qt", "qt framework"),
    "WPF": ("wpf",),
    "WinForms": ("winforms",),
    "Blazor": ("blazor",),
    "Electron": ("electron",),
    "Tauri": ("tauri",),
    "IoT": ("iot",),
    "Embedded": ("embedded",),
    "Networking": ("networking",),
    "System Design": ("system design",),
    "Caching": ("caching", "caching layer"),
    "Message Queue": ("message queue",),
    "ActiveMQ": ("activemq",),
    "Celery": ("celery",),
    "Grafana": ("grafana",),
    "Prometheus": ("prometheus",),
    "Sentry": ("sentry",),
    "Loki": ("loki",),
    "Better Stack": ("better stack",),
    "Tailscale": ("tailscale",),
    "Cloudflare": ("cloudflare",),
    "Playwright": ("playwright",),
    "Puppeteer": ("puppeteer",),
    "Appium": ("appium",),
    "JUnit": ("junit",),
    "PyTest": ("pytest",),
    "Jest": ("jest",),
    "Airflow": ("airflow",),
    "Snowflake": ("snowflake",),
    "Databricks": ("databricks",),
    "BigQuery": ("bigquery",),
    "OpenCV": ("opencv",),
    "Scikit-Learn": ("scikit-learn",),
    "Keras": ("keras",),
    "Hugging Face": ("huggingface", "hugging face"),
    "Linear Algebra": ("linear algebra",),
    "Game Loop": ("game loop",),
    "Game Engine": ("game engine",),
    "Simulation": ("simulation",),
    "UAV": ("uav",),
    "QGroundControl": ("qgroundcontrol",),
}
SKILL_NORMALIZATION_MAP: Dict[str, str] = {
    alias: canonical
    for canonical, aliases in _CANONICAL_SKILL_ALIASES.items()
    for alias in aliases
}

BLACKLIST_SKILL_TOKENS = (
    # Kỹ năng mềm
    "giao tiếp", "giải quyết vấn đề", "giải quyết", "làm việc nhóm", "thuyết trình", "quản lý thời gian",
    "tư duy logic", "tư duy", "chăm chỉ", "cẩn thận", "cầu tiến", "chịu áp lực", "áp lực",
    "lãnh đạo", "đàm phán", "sáng tạo", "trách nhiệm", "trung thực", "bình tĩnh", "ứng biến",
    "lắng nghe", "chỉn chu", "nhiệt huyết", "học hỏi", "chủ động", "linh hoạt", "kpi",
    "sắp xếp công việc", "gắn bó", "quản trị", "quản lý nhân sự", "quản lý kho", "quản lý",
    # Ngoại ngữ & tin học văn phòng
    "tiếng anh", "tiếng nhật", "tiếng trung", "tiếng hàn", "ngoại ngữ", "english", "japanese",
    "tin học văn phòng", "tin học", "word", "excel", "powerpoint", "office", "soạn thảo",
    # Phi IT & từ chung chung
    "mặt bằng", "nhà hàng", "bán lẻ", "deal giá", "bản vẽ", "cơ khí", "chế tạo máy", "chế tạo",
    "cad", "autocad", "solidworks", "inventor", "kho", "vận tải", "vận chuyển", "giao nhận",
    "điều phối", "đơn hàng", "kế toán", "nhân sự", "trợ lý", "marketing", "kinh doanh", "sales",
    "sale", "kol", "koc", "creator", "thời trang", "thương mại điện tử", "tốt nghiệp",
    "hợp đồng", "thi công", "kiến trúc", "khách sạn", "khảo sát", "mạng lưới",
    "customer", "service", "cskh", "khách hàng", "tiktok", "instagram", "shopee", "lazada",
    "đơn vị", "đánh giá", "viết code sạch", "lập trình", "phần mềm", "website", "ứng dụng",
    "công cụ", "tool", "kiến thức", "chuyển đổi hệ thống", "hệ thống chịu tải", "bảo mật",
    "mới tốt nghiệp", "hoặc azure", "hoặc php", "xây dựng", "3d", "thiết kế 2d", "thiết kế 3d", "storyboard",
)

_SYMBOL_REGEX_SKILLS = [
    (r"(?:^|[\s,;/()+-])(c\+\+|cpp)(?:$|[\s,;/()+-])", "C++"),
    (r"(?:^|[\s,;/()+-])(c#|csharp|c sharp)(?:$|[\s,;/()+-])", "C#"),
    (r"(?:^|[\s,;/()+-])(\.net|dotnet|asp\.net|\.net core)(?:$|[\s,;/()+-])", ".NET"),
]
_WORD_REGEX_SKILLS = [
    ("golang", "Golang"), ("python", "Python"), ("java", "Java"),
    ("javascript", "JavaScript"), ("typescript", "TypeScript"), ("php", "PHP"),
    (r"ruby(?:\s+on\s+rails)?|rails", "Ruby on Rails"), ("ruby", "Ruby"), ("rust", "Rust"),
    ("swiftui", "SwiftUI"), ("swift", "Swift"), ("kotlin", "Kotlin"), ("dart", "Dart"),
    ("scala", "Scala"), (r"html5?|css3?|html/css", "HTML/CSS"),
    (r"react(?:js|\.js)?", "ReactJS"), (r"vue(?:js|\.js)?", "VueJS"),
    (r"angular(?:js)?", "Angular"), (r"next(?:js|\.js)?", "NextJS"),
    (r"nuxt(?:js|\.js)?", "NuxtJS"), ("svelte", "Svelte"), (r"tailwind(?:css)?", "TailwindCSS"),
    ("bootstrap", "Bootstrap"), ("jquery", "jQuery"), ("redux", "Redux"),
    ("flutter", "Flutter"), (r"react\s*native", "React Native"),
    (r"jetpack\s*compose", "Jetpack Compose"), ("android", "Android"), ("ios", "iOS"),
    ("unity", "Unity"), (r"unreal\s*engine", "Unreal Engine"),
    (r"cocos(?:\s*creator)?", "Cocos Creator"), (r"node(?:js|\.js)?", "NodeJS"),
    (r"express(?:js)?", "Express"), (r"nest(?:js)?", "NestJS"),
    (r"spring\s*boot|springboot|spring", "Spring Boot"), ("mybatis", "MyBatis"),
    ("jpa|hibernate", "JPA/Hibernate"), ("django", "Django"), ("fastapi", "FastAPI"),
    ("flask", "Flask"), ("laravel", "Laravel"), (r"sql\s*server|mssql", "SQL Server"),
    ("mysql", "MySQL"), (r"postgres(?:ql)?", "PostgreSQL"), ("mongodb|mongo", "MongoDB"),
    ("mariadb", "MariaDB"), ("sqlite", "SQLite"), ("oracle", "Oracle"),
    ("firebase", "Firebase"), ("sql", "SQL"), ("redis", "Redis"),
    ("elasticsearch", "Elasticsearch"), (r"kafka|apache\s*kafka", "Kafka"),
    ("rabbitmq", "RabbitMQ"), ("docker", "Docker"), ("kubernetes|k8s", "Kubernetes"),
    (r"aws|amazon\s+web\s+services", "AWS"), ("azure", "Azure"),
    (r"gcp|google\s+cloud", "GCP"), ("ci/?cd", "CI/CD"), ("linux", "Linux"),
    ("jenkins", "Jenkins"), ("terraform", "Terraform"), ("ansible", "Ansible"),
    ("nginx", "Nginx"), ("git|github|gitlab", "Git"), (r"rest(?:ful)?(?:\s*apis?)?", "RESTful API"),
    ("graphql", "GraphQL"), ("grpc", "gRPC"), ("websockets?", "WebSocket"),
    ("microservices?", "Microservices"), (r"oop|object[-\s]oriented", "OOP"),
    (r"design\s*patterns?", "Design Patterns"), ("mvc", "MVC"),
    (r"unit\s*test(?:ing)?", "Unit Testing"), (r"integration\s*test(?:ing)?", "Integration Testing"),
    (r"automation\s*test(?:ing)?", "Automation Testing"), (r"manual\s*test(?:ing)?", "Manual Testing"),
    ("selenium", "Selenium"), ("jmeter", "JMeter"), ("postman", "Postman"),
    ("cypress", "Cypress"), ("playwright", "Playwright"), ("pytest", "PyTest"),
    ("junit", "JUnit"), ("jest", "Jest"), (r"machine\s*learning", "Machine Learning"),
    (r"deep\s*learning", "Deep Learning"), ("pytorch", "PyTorch"), ("tensorflow", "TensorFlow"),
    (r"llm|large\s+language\s+models?", "LLM"), (r"nlp|natural\s+language\s+processing", "NLP"),
    (r"computer\s*vision", "Computer Vision"), (r"power\s*bi|powerbi", "Power BI"),
    ("tableau", "Tableau"), (r"apache\s*spark|pyspark", "Spark"), ("hadoop", "Hadoop"),
    ("airflow", "Airflow"), ("bigquery", "BigQuery"), ("snowflake", "Snowflake"),
    ("scikit-?learn", "Scikit-Learn"), ("opencv", "OpenCV"), ("agile|scrum", "Agile/Scrum"),
    ("jira", "Jira"), ("figma", "Figma"), (r"embedded|rtos|firmware", "Embedded"),
    ("iot", "IoT"), (r"blockchain|web3|solidity|smart\s*contracts?", "Blockchain"),
    (r"sap(?:\s*abap)?", "SAP ABAP"),
]
REGEX_SKILLS: List[Tuple[str, str]] = _SYMBOL_REGEX_SKILLS + [
    (rf"\b(?:{pat})\b", canonical) for pat, canonical in _WORD_REGEX_SKILLS
]
_COMPILED_REGEX_SKILLS = [(re.compile(pat, re.IGNORECASE), canonical) for pat, canonical in REGEX_SKILLS]
CANONICAL_TECH_SET = set(SKILL_NORMALIZATION_MAP.values()) | {c for _, c in REGEX_SKILLS}
_PARENT_CHILD_OVERRIDES = (
    ("Spring Boot", "Spring"),
    ("React Native", "ReactJS"),
    ("Ruby on Rails", "Ruby"),
)

NON_IT_KEYWORDS = (
    "kế toán", "thu ngân", "nhân sự", "hành chính", "tuyển dụng", "bán hàng", "telesale", "telesales",
    "kinh doanh", "chăm sóc khách hàng", "cskh", "customer service", "lễ tân", "tiếp tân", "trợ lý",
    "thư ký", "bảo vệ", "tài xế", "lái xe", "giao hàng", "shipper", "phục vụ", "pha chế", "tạp vụ",
    "buồng phòng", "khách sạn", "nhà hàng", "spa", "thẩm mỹ", "người mẫu", "mẫu ảnh", "diễn viên",
    "thời trang", "marketing", "truyền thông", "biên tập", "copywriter", "seo", "dịch thuật",
    "phiên dịch", "booking", "kol", "koc", "tiktoker", "livestream", "affiliate", "chạy quảng cáo",
    "cơ khí", "chế tạo máy", "bản vẽ", "kết cấu", "xây dựng", "kiến trúc", "nội thất", "thi công",
    "mặt bằng", "bất động sản", "địa ốc", "kho bãi", "quản lý kho", "thủ kho", "vận tải",
    "vận chuyển", "giao nhận", "điều phối đơn hàng", "logistics", "xuất nhập khẩu", "thu mua",
    "mua hàng", "bảo trì cơ điện", "điện dân dụng", "điện nước", "điều hòa", "điện lạnh",
    "thông gió", "lò hơi", "ô tô", "lái cẩu", "vận hành bưu cục", "vận hành kho", "dự toán",
)
NON_IT_BOUNDARY_RE = re.compile(
    r"\b(?:sales?|ads|bếp|mộc|thợ\s+hàn|bán\s+lẻ|nhân\s+viên\s+bán)\b",
    re.IGNORECASE,
)

# Danh mục 63 tỉnh/thành phố chuẩn tiếng Việt có dấu + hình thức làm việc đặc thù
PROVINCE_MAP = [
    (r"\b(?:hà nội|ha noi|tp\.?\s*hà nội|hn)\b", "Hà Nội"),
    (r"\b(?:hồ chí minh|ho chi minh|tp\.?\s*hcm|hcm|hcmc|sài gòn|sai gon)\b", "Hồ Chí Minh"),
    (r"\b(?:đà nẵng|da nang)\b", "Đà Nẵng"),
    (r"\b(?:hải phòng|hai phong)\b", "Hải Phòng"),
    (r"\b(?:cần thơ|can tho)\b", "Cần Thơ"),
    (r"\b(?:an giang|long xuyên)\b", "An Giang"),
    (r"\b(?:bà rịa|vũng tàu|ba ria|vung tau)\b", "Bà Rịa - Vũng Tàu"),
    (r"\b(?:bắc giang|bac giang)\b", "Bắc Giang"),
    (r"\b(?:bắc kạn|bac kan)\b", "Bắc Kạn"),
    (r"\b(?:bạc liêu|bac lieu)\b", "Bạc Liêu"),
    (r"\b(?:bắc ninh|bac ninh|từ sơn)\b", "Bắc Ninh"),
    (r"\b(?:bến tre|ben tre)\b", "Bến Tre"),
    (r"\b(?:bình định|binh dinh|quy nhơn|quy nhon)\b", "Bình Định"),
    (r"\b(?:bình dương|binh duong|thủ dầu một|thu dau mot|dĩ an|di an|thuận an)\b", "Bình Dương"),
    (r"\b(?:bình phước|binh phuoc|đồng xoài)\b", "Bình Phước"),
    (r"\b(?:bình thuận|binh thuan|phan thiết)\b", "Bình Thuận"),
    (r"\b(?:cà mau|ca mau)\b", "Cà Mau"),
    (r"\b(?:cao bằng|cao bang)\b", "Cao Bằng"),
    (r"\b(?:đắk lắk|dak lak|buôn ma thuột)\b", "Đắk Lắk"),
    (r"\b(?:đắk nông|dak nong)\b", "Đắk Nông"),
    # Negative lookahead tránh khớp nhầm đường Điện Biên Phủ ở HN/HCM
    (r"\b(?:điện biên(?!\s*phủ)|dien bien(?!\s*phu))\b", "Điện Biên"),
    (r"\b(?:đồng nai|dong nai|biên hòa|bien hoa)\b", "Đồng Nai"),
    (r"\b(?:đồng tháp|dong thap|cao lãnh)\b", "Đồng Tháp"),
    (r"\b(?:gia lai|pleiku)\b", "Gia Lai"),
    (r"\b(?:hà giang|ha giang)\b", "Hà Giang"),
    (r"\b(?:hà nam|ha nam|phủ lý)\b", "Hà Nam"),
    (r"\b(?:hà tĩnh|ha tinh)\b", "Hà Tĩnh"),
    (r"\b(?:hải dương|hai duong)\b", "Hải Dương"),
    (r"\b(?:hậu giang|hau giang)\b", "Hậu Giang"),
    (r"\b(?:hòa bình|hoa binh)\b", "Hòa Bình"),
    (r"\b(?:hưng yên|hung yen)\b", "Hưng Yên"),
    (r"\b(?:khánh hòa|khanh hoa|nha trang)\b", "Khánh Hòa"),
    (r"\b(?:kiên giang|kien giang|rạch giá|phú quốc|phu quoc)\b", "Kiên Giang"),
    (r"\b(?:kon tum)\b", "Kon Tum"),
    (r"\b(?:lai châu|lai chau)\b", "Lai Châu"),
    (r"\b(?:lâm đồng|lam dong|đà lạt|da lat)\b", "Lâm Đồng"),
    (r"\b(?:lạng sơn|lang son)\b", "Lạng Sơn"),
    (r"\b(?:lào cai|lao cai|sa pa|sapa)\b", "Lào Cai"),
    (r"\b(?:long an|tân an)\b", "Long An"),
    (r"\b(?:nam định|nam dinh)\b", "Nam Định"),
    (r"\b(?:nghệ an|nghe an|tp\.?\s*vinh)\b", "Nghệ An"),
    (r"\b(?:ninh bình|ninh binh)\b", "Ninh Bình"),
    (r"\b(?:ninh thuận|ninh thuan|phan rang)\b", "Ninh Thuận"),
    (r"\b(?:phú thọ|phu tho|việt trì)\b", "Phú Thọ"),
    (r"\b(?:phú yên|phu yen|tuy hòa)\b", "Phú Yên"),
    (r"\b(?:quảng bình|quang binh|đồng hới)\b", "Quảng Bình"),
    (r"\b(?:quảng nam|quang nam|tam kỳ|hội an|hoi an)\b", "Quảng Nam"),
    (r"\b(?:quảng ngãi|quang ngai)\b", "Quảng Ngãi"),
    (r"\b(?:quảng ninh|quang ninh|hạ long|ha long|cẩm phả|uông bí|móng cái)\b", "Quảng Ninh"),
    (r"\b(?:quảng trị|quang tri|đông hà)\b", "Quảng Trị"),
    (r"\b(?:sóc trăng|soc trang)\b", "Sóc Trăng"),
    (r"\b(?:sơn la|son la)\b", "Sơn La"),
    (r"\b(?:tây ninh|tay ninh)\b", "Tây Ninh"),
    (r"\b(?:thái bình|thai binh)\b", "Thái Bình"),
    (r"\b(?:thái nguyên|thai nguyen)\b", "Thái Nguyên"),
    (r"\b(?:thanh hóa|thanh hoa)\b", "Thanh Hóa"),
    (r"\b(?:thừa thiên huế|thua thien hue|tp\.?\s*huế|huế)\b", "Thừa Thiên Huế"),
    (r"\b(?:tiền giang|tien giang|mỹ tho|my tho)\b", "Tiền Giang"),
    (r"\b(?:trà vinh|tra vinh)\b", "Trà Vinh"),
    (r"\b(?:tuyên quang|tuyen quang)\b", "Tuyên Quang"),
    (r"\b(?:vĩnh long|vinh long)\b", "Vĩnh Long"),
    (r"\b(?:vĩnh phúc|vinh phuc|vĩnh yên|phúc yên)\b", "Vĩnh Phúc"),
    (r"\b(?:yên bái|yen bai)\b", "Yên Bái"),
    (r"\b(?:toàn quốc|toan quoc)\b", "Toàn quốc"),
    (r"\b(?:remote|từ xa|tu xa|wfh|work from home)\b", "Remote"),
    (r"\b(?:nước ngoài|nuoc ngoai|quốc tế|quoc te|international|japan|nhật bản|singapore|malaysia|thailand|taiwan)\b", "Nước ngoài"),
]

DISTRICT_TO_CITY_MAP = [
    (r"\b(?:ba đình|hoàn kiếm|tây hồ|long biên|cầu giấy|đống đa|hai bà trưng|hoàng mai|thanh xuân|nam từ liêm|bắc từ liêm|hà đông|sơn tây|đông anh|gia lâm|hoài đức|thạch thất|thanh trì|mê linh|chương mỹ|đan phượng|quốc oai)\b", "Hà Nội"),
    (r"\b(?:quận\s*(?:1|2|3|4|5|6|7|8|9|10|11|12|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|mười một|mười hai)|thủ đức|thu duc|bình thạnh|phú nhuận|tân bình|tân phú|gò vấp|bình tân|bình chánh|hóc môn|nhà bè|củ chi|cần giờ)\b", "Hồ Chí Minh"),
    (r"\b(?:hải châu|thanh khê|sơn trà|ngũ hành sơn|liên chiểu|cẩm lệ|hòa vang)\b", "Đà Nẵng"),
    (r"\b(?:bắc tân uyên|bến cát|tân uyên|bàu bàng)\b", "Bình Dương"),
    (r"\b(?:long thành|nhơn trạch|trảng bom|long khánh)\b", "Đồng Nai"),
    (r"\b(?:đức hòa|bến lức|cần giuộc|cần đước)\b", "Long An"),
    (r"\b(?:kim bảng|duy tiên)\b", "Hà Nam"),
    (r"\b(?:quảng yên|đông triều)\b", "Quảng Ninh"),
    (r"\b(?:thái thụy|tiền hải)\b", "Thái Bình"),
    (r"\b(?:tân thành|phú mỹ|xuyên mộc)\b", "Bà Rịa - Vũng Tàu"),
    (r"\b(?:an dương|thủy nguyên|kiến an|hồng bàng|lê chân|ngô quyền|hải an)\b", "Hải Phòng"),
    (r"\b(?:ninh kiều|bình thủy|cái răng|ô môn)\b", "Cần Thơ"),
]

_COMPILED_PROVINCE_MAP = [(re.compile(pat), canon) for pat, canon in PROVINCE_MAP]
_COMPILED_DISTRICT_MAP = [(re.compile(pat), city) for pat, city in DISTRICT_TO_CITY_MAP]

_JOB_LEVEL_RULES = (
    (("manager", "trưởng phòng", "giám đốc", "director"), "Manager"),
    (("leader", "lead", "trưởng nhóm", "head"), "Lead"),
    (("senior", "sr."), "Senior"),
    (("middle", "mid"), "Middle"),
    (("junior", "jr."), "Junior"),
    (("fresher",), "Fresher"),
    (("intern", "thực tập"), "Intern"),
)
_LEVEL_RAW_EXTRA_RULES = (
    (("quản lý", "cấp quản lý", "trưởng ban"), "Manager"),
    (("trưởng bộ phận",), "Lead"),
    (("mới tốt nghiệp", "mới ra trường", "new grad"), "Fresher"),
    (("thực tập sinh", "sinh viên thực tập", "trainee"), "Intern"),
)
_JOB_ROLE_RULES = (
    (("backend", "back-end", "java", "python", "golang", "php", ".net", "c#", "node"), "Backend"),
    (("frontend", "front-end", "react", "vue", "angular"), "Frontend"),
    (("fullstack", "full-stack"), "Fullstack"),
    (("ai", "machine learning", "data", "deep learning", "nlp", "computer vision", "bi"), "AI/Data"),
    (("devops", "cloud", "sre", "system", "infrastructure"), "DevOps"),
    (("qa", "qc", "tester", "kiểm thử"), "QA"),
    (("mobile", "android", "ios", "flutter", "react native", "kotlin", "swift"), "Mobile"),
    (("security", "cyber", "an ninh", "an toàn thông tin"), "Security"),
)
_EXP_FALLBACK_RULES = (
    (("director", "giám đốc"), 7.0),
    (("lead", "leader", "manager", "trưởng phòng", "trưởng nhóm", "head"), 5.0),
    (("senior", "sr."), 3.5),
    (("middle", "mid"), 2.0),
    (("junior", "jr."), 1.0),
)

# ==============================================================================
# CÁC HÀM BÓC TÁCH & CHUẨN HÓA DỮ LIỆU THUẦN TÚY
# ==============================================================================
def finalize_canonical_skills(found_skills: List[str]) -> str:
    """Giữ các kỹ năng IT chuẩn trong CANONICAL_TECH_SET và khử trùng lặp cha-con."""
    final_skills: List[str] = []
    for s in found_skills:
        if s in CANONICAL_TECH_SET and s not in final_skills:
            final_skills.append(s)
    for child, parent in _PARENT_CHILD_OVERRIDES:
        if child in final_skills and parent in final_skills:
            final_skills.remove(parent)
    return ", ".join(final_skills)


def _scan_regex_skills(text: str, found_skills: List[str]) -> None:
    if not text:
        return
    for pattern, canonical in _COMPILED_REGEX_SKILLS:
        if canonical not in found_skills and pattern.search(text):
            found_skills.append(canonical)


def normalize_skill_string(raw_skill: str) -> List[str]:
    """Chuẩn hóa một token kỹ năng về danh sách tên chính tắc; bỏ qua kỹ năng mềm/phi IT."""
    s = raw_skill.strip()
    if not s:
        return []
    clean_lower = re.sub(r"[()]", "", s).strip().lower()
    if any(tok in clean_lower for tok in BLACKLIST_SKILL_TOKENS):
        return []

    m_paren = re.search(r"\((.*?)\)", s)
    if m_paren:
        prefix = re.sub(r"\(.*?\)", "", s).strip().lower()
        resolved: List[str] = []
        for sub in (it.strip() for it in m_paren.group(1).split(",") if it.strip()):
            resolved.extend(normalize_skill_string(sub))
        if prefix in SKILL_NORMALIZATION_MAP:
            p_canon = SKILL_NORMALIZATION_MAP[prefix]
            if p_canon not in resolved:
                resolved.insert(0, p_canon)
        if resolved:
            return list(dict.fromkeys(resolved))

    if clean_lower in SKILL_NORMALIZATION_MAP:
        return [SKILL_NORMALIZATION_MAP[clean_lower]]
    for k, v in SKILL_NORMALIZATION_MAP.items():
        if len(k) >= 3 and (k == clean_lower or f" {k} " in f" {clean_lower} "):
            return [v]
    return []


def extract_skills_from_text_and_tags(raw_tags: List[str], text: str = "", job_title: str = "") -> str:
    """Chuẩn hóa danh sách tag kỹ năng và quét bổ sung từ tiêu đề/nội dung JD."""
    found_skills: List[str] = []
    for raw in raw_tags:
        if not raw:
            continue
        for item in re.split(r"[,;/|]", str(raw)):
            for norm in normalize_skill_string(item):
                if norm in CANONICAL_TECH_SET and norm not in found_skills:
                    found_skills.append(norm)
            _scan_regex_skills(item, found_skills)

    _scan_regex_skills(f"{job_title} {text}".strip(), found_skills)
    return finalize_canonical_skills(found_skills)


def extract_skills_from_jd(jd_soup: Optional[BeautifulSoup], job_title: str = "") -> str:
    """Trích xuất kỹ năng IT từ thẻ 'Kỹ năng cần/nên có', mục 'Yêu cầu ứng viên' hoặc tiêu đề JD."""
    found_skills: List[str] = []
    if jd_soup:
        raw_items: List[str] = []
        tag_blocks = jd_soup.select(".required-tag__content") or jd_soup.select(".required-tag")
        for block in tag_blocks:
            text = block.get_text(separator=" ", strip=True)
            if any(k in text.lower() for k in ("kỹ năng cần có", "kỹ năng nên có", "kỹ năng:")):
                cleaned = re.sub(r"^(?:kỹ năng cần có|kỹ năng nên có|kỹ năng)\s*[:|]?", "", text, flags=re.IGNORECASE).strip()
                if cleaned:
                    raw_items.extend(it.strip() for it in re.split(r",\s*(?![^()]*\))", cleaned) if it.strip())
        for item in raw_items:
            for norm in normalize_skill_string(item):
                if len(norm) > 1 and norm not in found_skills:
                    found_skills.append(norm)

        if not found_skills:
            req_text = ""
            for item in jd_soup.select(".box-job-information-detail-item"):
                h = item.select_one(".box-job-information-detail-item__title--title, h2, h3")
                h_name = h.get_text(strip=True).lower() if h else ""
                if any(k in h_name for k in ("yêu cầu ứng viên", "kỹ năng ứng viên", "candidate requirements", "yêu cầu")):
                    req_text = item.get_text(separator=" ", strip=True)
                    break
            _scan_regex_skills(f"{job_title} {req_text}", found_skills)

    if not found_skills and job_title:
        _scan_regex_skills(job_title, found_skills)
    return finalize_canonical_skills(found_skills)


def extract_skills_from_listing_card(card: BeautifulSoup, job_title: str) -> str:
    """Trích xuất kỹ năng IT chuẩn từ thẻ tin danh sách và tiêu đề."""
    raw_tags = [
        el.get_text(separator=",", strip=True)
        for el in card.select(".skill, .skills, .tag, .box-tag, .job-tag, .label-skill, a[href*='skill']")
    ]
    return extract_skills_from_text_and_tags(raw_tags, card.get_text(separator=" ", strip=True), job_title)


def parse_salary_range(salary_raw: Optional[str]) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Quy đổi chuỗi mức lương thô về (min, max, mean) theo đơn vị Triệu VNĐ/tháng."""
    if not salary_raw or not isinstance(salary_raw, str):
        return None, None, None
    text = salary_raw.strip().lower()
    if any(k in text for k in ("thoả thuận", "thỏa thuận", "thương lượng", "cạnh tranh", "negotiable", "competitive")):
        return None, None, None

    # Chỉ bỏ dấu phân cách hàng nghìn (vd: 15.000.000, 1,500) nhưng giữ thập phân (37.4 triệu)
    clean_text = re.sub(r"(?<=\d)[.,](?=\d{3}\b)", "", text).replace(",", ".")
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", clean_text)]
    if not nums:
        return None, None, None

    is_usd = "$" in text or "usd" in text
    converted = [
        (x * (USD_TO_MILLION_VND / 1000.0) if x >= 100 else x * USD_TO_MILLION_VND)
        if is_usd
        else (x / 1_000_000 if x >= 1_000_000 else x)
        for x in nums
    ]

    s_min: Optional[float] = None
    s_max: Optional[float] = None
    if len(converted) >= 2:
        s_min, s_max = round(min(converted[0], converted[1]), 2), round(max(converted[0], converted[1]), 2)
        s_mean: Optional[float] = round((s_min + s_max) / 2, 2)
    else:
        val = round(converted[0], 2)
        if any(w in text for w in ("tới", "lên tới", "đến", "upto", "up to", "tối đa", "dưới")):
            s_max, s_mean = val, val
        elif any(w in text for w in ("từ", "trên", "tối thiểu", "from")):
            s_min, s_mean = val, val
        else:
            s_min, s_max, s_mean = val, val, val

    if s_mean is None or s_mean < 0.5 or s_mean > 300.0:
        return None, None, None
    return s_min, s_max, s_mean


def _normalize_numeric_salary(
    s_min_raw: Optional[float],
    s_max_raw: Optional[float],
    currency: str = "VND",
    is_yearly: bool = False,
) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Quy đổi giá trị lương số từ JSON API về Triệu VNĐ/tháng trong ngưỡng [0.5, 300.0]."""
    vals: List[float] = []
    for v in (s_min_raw, s_max_raw):
        if v is not None and float(v) > 0:
            x = float(v) / (12.0 if is_yearly else 1.0)
            if str(currency).upper() == "USD":
                x = x * (USD_TO_MILLION_VND / 1000.0) if x >= 100 else x * USD_TO_MILLION_VND
            elif x >= 100_000:
                x /= 1_000_000
            vals.append(round(x, 2))
        else:
            vals.append(0.0)

    lo, hi = vals[0], vals[1]
    if lo > 0 and hi > 0:
        s_min, s_max = min(lo, hi), max(lo, hi)
        s_mean = round((s_min + s_max) / 2, 2)
    elif hi > 0:
        s_min, s_max, s_mean = None, hi, hi
    elif lo > 0:
        s_min, s_max, s_mean = lo, None, lo
    else:
        return None, None, None

    if s_mean < 0.5 or s_mean > 300.0:
        return None, None, None
    return s_min, s_max, s_mean


_COMPANY_HISTORY_MARKERS = (
    "công ty có", "doanh nghiệp có", "tập đoàn có", "ngân hàng có",
    "lịch sử", "thành lập", "bề dày", "hình thành", "trên thị trường",
)


def _parse_exp_fragment(text: str, *, require_unit: bool = False) -> Optional[float]:
    """Quy đổi chuỗi kinh nghiệm (năm hoặc tháng) về số năm dạng float hợp lệ <= 15.0."""
    if not text or not text.strip():
        return None
    low = text.strip().lower()
    if m_schema_mo := re.search(r"occupationalexperiencerequirements[\s,:]+(\d+(?:\.\d+)?)\b", low):
        mo = float(m_schema_mo.group(1))
        if 0 <= mo <= 180:
            return round(mo / 12.0, 2)
    if any(k in low for k in ("chưa có", "không yêu cầu", "không đòi hỏi", "no experience", "fresher", "intern", "thực tập", "trainee")):
        return 0.0
    if any(k in low for k in ("dưới 1 năm", "< 1 năm", "<1 năm", "ít hơn 1 năm")):
        return 0.5

    if m_ym := re.search(r"(\d+(?:\.\d+)?)\s*(?:năm|years?)\s*(\d+(?:\.\d+)?)\s*(?:tháng|months?)\b", low):
        y, mo = float(m_ym.group(1)), float(m_ym.group(2))
        if 0 <= y <= 15 and 0 <= mo < 12:
            return round(y + mo / 12.0, 2)

    if m_mo := re.search(
        r"(\d+(?:\.\d+)?)\s*(?:-|đến|to)?\s*(\d+(?:\.\d+)?)?\s*(?:tháng|months?|mos?)(?!\s*(?:lương|thưởng))\b",
        low,
    ):
        months = [float(x) for x in m_mo.groups() if x is not None and 1 <= float(x) <= 60]
        if months:
            avg_mo = sum(months) / len(months)
            return round(avg_mo / 12.0, 2)

    if m_yr := re.search(r"(\d+(?:\.\d+)?)\s*(?:-|đến|to)?\s*(\d+(?:\.\d+)?)?\s*(?:năm|years?|yoe)\b", low):
        yrs = [float(x) for x in m_yr.groups() if x is not None and 0 <= float(x) <= 15]
        if yrs:
            return round(sum(yrs) / len(yrs), 1)

    if not require_unit and not any(w in low for w in ("tháng", "month", "lương", "thưởng", "tuổi", "triệu", "usd", "$")):
        nums = [float(x) for x in re.findall(r"\b\d+(?:\.\d+)?\b", low) if 0 <= float(x) <= 15]
        if nums:
            pair = nums[:2]
            return round(sum(pair) / len(pair), 1)
    return None


def _extract_experience_info(exp_raw: Optional[str], job_title: str = "", jd_text: str = "") -> Tuple[float, bool]:
    """Trả về (số năm kinh nghiệm quy chuẩn, có thông tin xác thực hay không)."""
    if (val := _parse_exp_fragment(exp_raw or "", require_unit=False)) is not None:
        return val, True

    t = job_title.strip().lower()
    if any(k in t for k in ("intern", "thực tập", "trainee", "fresher")):
        return 0.0, True
    if (val := _parse_exp_fragment(t, require_unit=True)) is not None:
        return val, True

    if jd_text:
        jd_lower = jd_text.lower()
        jd_patterns = (
            r"(\d+(?:\.\d+)?)\s*(?:-|đến|to)?\s*(\d+(?:\.\d+)?)?\s*(?:năm|years?|tháng|months?)(?!\s*(?:lương|thưởng))\s*(?:kinh nghiệm|experience)",
            r"(?:kinh nghiệm|experience)\s*(?:từ|tối thiểu|ít nhất|from|at least|>=)?\s*(\d+(?:\.\d+)?)\s*(?:-|đến|to)?\s*(\d+(?:\.\d+)?)?\s*(?:năm|years?|tháng|months?)(?!\s*(?:lương|thưởng))\b",
        )
        for pat in jd_patterns:
            for m_jd in re.finditer(pat, jd_lower):
                context_before = jd_lower[max(0, m_jd.start() - 40):m_jd.start()]
                if any(marker in context_before for marker in _COMPANY_HISTORY_MARKERS):
                    continue
                if (val := _parse_exp_fragment(m_jd.group(0), require_unit=True)) is not None:
                    return val, True

    for keywords, fallback in _EXP_FALLBACK_RULES:
        if any(k in t for k in keywords):
            return fallback, True
    return 0.0, False


def parse_experience_years(exp_raw: Optional[str], job_title: str = "", jd_text: str = "") -> float:
    """Chuẩn hóa số năm kinh nghiệm về năm (float); không có thông tin -> 0.0."""
    years, _ = _extract_experience_info(exp_raw, job_title, jd_text)
    return years


def parse_job_level(title: str, exp_years: Optional[float] = None, level_raw: str = "") -> str:
    """Xác định job_level từ tiêu đề / metadata / số năm xác thực; thiếu thông tin -> Unknown."""
    t = title.lower()
    for keywords, label in _JOB_LEVEL_RULES:
        if any(k in t for k in keywords):
            return label

    if level_raw:
        lvl = level_raw.strip().lower()
        for keywords, label in _JOB_LEVEL_RULES + _LEVEL_RAW_EXTRA_RULES:
            if any(k in lvl for k in keywords):
                return label

    if exp_years is not None:
        if exp_years >= 5:
            return "Senior"
        if exp_years >= 2:
            return "Middle"
        if exp_years >= 1:
            return "Junior"

    return "Unknown"


def parse_job_role(title: str) -> str:
    t = title.lower()
    for keywords, role in _JOB_ROLE_RULES:
        if any(k in t for k in keywords):
            return role
    return "Software Engineer"


def _match_location_patterns(text_lower: str, patterns: List[Tuple[re.Pattern, str]]) -> List[str]:
    found: List[str] = []
    for regex, canonical in patterns:
        if regex.search(text_lower) and canonical not in found:
            found.append(canonical)
    return found


def parse_location(loc_raw: Optional[str]) -> str:
    """Chuẩn hóa địa điểm strictly về cấp Tỉnh/Thành phố (ánh xạ quận/huyện về thành phố cha)."""
    if not loc_raw:
        return "Chưa xác định"
    text_lower = str(loc_raw).strip().lower()
    found = _match_location_patterns(text_lower, _COMPILED_PROVINCE_MAP)
    if not found:
        found = _match_location_patterns(text_lower, _COMPILED_DISTRICT_MAP)
    return ", ".join(found) if found else "Khác"


def parse_company_size_tier(raw_size: Optional[str], company_name: str = "") -> str:
    """Phân tầng quy mô doanh nghiệp; nếu không có thông tin -> Unknown."""
    if raw_size:
        nums = [int(n) for n in re.findall(r"\d+", raw_size.replace(".", "").replace(",", ""))]
        if nums:
            val = max(nums)
            if val < 50:
                return "Small"
            if val <= 300:
                return "Medium"
            return "Large" if val <= 1000 else "Very Large"
    c = company_name.lower()
    if any(k in c for k in ("ngân hàng", "tập đoàn", "viettel", "fpt", "huawei", "vnpt", "vng", "mb", "sacombank", "vietcombank")):
        return "Very Large"
    if any(k in c for k in ("chứng khoán", "bảo hiểm", "viễn thông", "quốc tế")):
        return "Large"
    return "Unknown"


def parse_posted_date_topcv(text: str) -> str:
    """Quy đổi thời gian đăng tin tương đối ('2 tuần trước', 'DD/MM/YYYY') về YYYY-MM-DD."""
    now = datetime.now()
    if not text:
        return now.strftime("%Y-%m-%d")
    t = text.lower()
    if m_weeks := re.search(r"(\d+)\s+tuần\s+trước", t):
        return (now - timedelta(days=int(m_weeks.group(1)) * 7)).strftime("%Y-%m-%d")
    if m_days := re.search(r"(\d+)\s+ngày\s+trước", t):
        return (now - timedelta(days=int(m_days.group(1)))).strftime("%Y-%m-%d")
    if "hôm qua" in t:
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")
    if any(k in t for k in ("hôm nay", "giờ trước", "phút trước", "vừa xong")):
        return now.strftime("%Y-%m-%d")
    if m_date := re.search(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", t):
        day, month, year = m_date.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"
    return now.strftime("%Y-%m-%d")


def is_valid_it_job(title: str) -> bool:
    t = title.lower()
    return not any(k in t for k in NON_IT_KEYWORDS) and not NON_IT_BOUNDARY_RE.search(t)


# ==============================================================================
# LƯU TRỮ CSV & ĐIỀU PHỐI BẢN GHI DÙNG CHUNG
# ==============================================================================
CSV_LOCK = threading.Lock()


def _build_job_record(
    *,
    title: str,
    tech_stack: str,
    location: str,
    company_name: str,
    company_size: str,
    experience_years: float,
    salary_min: Optional[float],
    salary_max: Optional[float],
    salary_mean: float,
    posted_date: str,
    script_date: str,
    job_url: str,
    exp_years_known: bool = True,
    level_raw: str = "",
) -> Dict[str, Any]:
    exp_for_level = experience_years if exp_years_known else None
    return {
        "job_role": parse_job_role(title),
        "job_level": parse_job_level(title, exp_for_level, level_raw),
        "location": location,
        "company_name": company_name,
        "company_size": company_size,
        "experience_years": experience_years,
        "tech_stack": tech_stack,
        "salary_min": salary_min if salary_min is not None else salary_mean,
        "salary_max": salary_max if salary_max is not None else salary_mean,
        "salary_mean": salary_mean,
        "posted_date": posted_date,
        "script_date": script_date,
        "job_url": job_url,
    }


def append_single_job_to_csv(record: Dict[str, Any], file_path: str) -> None:
    """Ghi tức thời 1 dòng dữ liệu vào CSV (thread-safe)."""
    with CSV_LOCK:
        file_exists = os.path.exists(file_path) and os.path.getsize(file_path) > 0
        with open(file_path, mode="a", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=SCHEMA_COLUMNS)
            if not file_exists:
                writer.writeheader()
            writer.writerow({col: record.get(col, "") for col in SCHEMA_COLUMNS})
            f.flush()


def load_seen_urls(out_path: str, output_filename: str, overwrite: bool) -> set:
    seen_urls = set()
    if not overwrite and os.path.exists(out_path):
        try:
            with open(out_path, mode="r", encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("job_url"):
                        seen_urls.add(row["job_url"])
            logger.info(f"📁 Đã có sẵn {len(seen_urls)} tin trong '{output_filename}'.")
        except Exception as e:
            logger.warning(f"Không thể đọc file cũ '{output_filename}': {e}. Sẽ tạo file mới.")
    return seen_urls


def save_raw_data(data: List[Dict[str, Any]], filename: str = "raw_jobs.csv", overwrite: bool = False) -> str:
    """Gộp dữ liệu mới vào data/raw/<filename>, khử trùng lặp theo job_url (giữ bản mới nhất)."""
    os.makedirs(RAW_DATA_DIR, exist_ok=True)
    out_path = os.path.join(RAW_DATA_DIR, filename)
    if not data and not os.path.exists(out_path):
        logger.warning("Không có dữ liệu để lưu.")
        return out_path

    existing_records: List[Dict[str, Any]] = []
    if not overwrite and os.path.exists(out_path):
        try:
            with open(out_path, mode="r", encoding="utf-8-sig", newline="") as f:
                existing_records = list(csv.DictReader(f))
        except Exception:
            pass

    deduped_by_url: Dict[str, Dict[str, Any]] = {}
    for row in existing_records + data:
        url = row.get("job_url")
        if url:
            deduped_by_url[url] = {col: row.get(col, "") for col in SCHEMA_COLUMNS}

    deduped = list(deduped_by_url.values())
    with open(out_path, mode="w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SCHEMA_COLUMNS)
        writer.writeheader()
        writer.writerows(deduped)

    logger.info(f"==> Đã lưu tích lũy tổng cộng {len(deduped)} dòng dữ liệu vào: {out_path}")
    return out_path


def _record_and_stream(
    record: Optional[Dict[str, Any]],
    seen_urls: set,
    jobs: List[Dict[str, Any]],
    out_path: str,
    target_rows: int,
) -> bool:
    """Kiểm tra điều kiện hợp lệ cuối và ghi tức thời bản ghi mới vào CSV."""
    if not record or len(seen_urls) >= target_rows:
        return False
    url = record.get("job_url")
    if not url or url in seen_urls or not str(record.get("tech_stack") or "").strip() or record.get("salary_mean") is None:
        return False

    seen_urls.add(url)
    jobs.append(record)
    append_single_job_to_csv(record, out_path)
    logger.info(
        f"  [#{len(seen_urls)}/{target_rows}] {record['job_role']:<10} | {record['location']:<12} | "
        f"{record['salary_mean']:>4}M | {record['company_name'][:25]} | Skills: {record['tech_stack'][:35]}"
    )
    return True


def _resolve_jds_concurrently(
    items: Iterable[Dict[str, Any]],
    worker_fn: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]],
    seen_urls: set,
    jobs: List[Dict[str, Any]],
    out_path: str,
    target_rows: int,
    workers: int,
) -> int:
    added = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(worker_fn, item) for item in items]
        for fut in as_completed(futures):
            if len(seen_urls) >= target_rows:
                break
            try:
                if _record_and_stream(fut.result(), seen_urls, jobs, out_path, target_rows):
                    added += 1
            except Exception:
                pass
    return added


def _http_get_soup(url: str, timeout: int = 15) -> Optional["BeautifulSoup"]:
    resp = requests.get(url, headers=HTTP_HEADERS, timeout=timeout)
    if resp.status_code != 200:
        return None
    return BeautifulSoup(resp.text, "html.parser")


# ==============================================================================
# SELENIUM & TRÌNH PHÂN TÍCH TOPCV (TRỰC TUYẾN / HTML NGOẠI TUYẾN)
# ==============================================================================
_thread_local = threading.local()
_all_active_drivers: List[Any] = []
_drivers_lock = threading.Lock()


class TopCVAccessBlockedError(RuntimeError):
    """Raised when TopCV returns a visible access-denied or bot-check page."""


def create_headless_driver():
    options = Options()
    for arg in (
        "--headless=new", "--window-size=1920,1080", "--disable-gpu", "--no-sandbox",
        "--disable-dev-shm-usage", f"user-agent={HTTP_HEADERS['User-Agent']} Chrome/131.0.0.0 Safari/537.36",
    ):
        options.add_argument(arg)
    options.add_experimental_option("prefs", {
        "profile.managed_default_content_settings.images": 2,
        "profile.default_content_setting_values.notifications": 2,
    })
    options.page_load_strategy = "eager"
    return webdriver.Chrome(options=options)


def get_thread_driver():
    driver = getattr(_thread_local, "driver", None)
    if driver is None:
        driver = create_headless_driver()
        _thread_local.driver = driver
        with _drivers_lock:
            _all_active_drivers.append(driver)
    return driver


def close_all_drivers() -> None:
    with _drivers_lock:
        for d in _all_active_drivers:
            try:
                d.quit()
            except Exception:
                pass
        _all_active_drivers.clear()


def build_topcv_search_page_url(search_url: str, page: int) -> str:
    if page < 1:
        raise ValueError("page must be a positive integer")
    if "{page}" in search_url:
        return search_url.format(page=page)
    parts = urlsplit(search_url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "page"] + [("page", str(page))]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def normalize_topcv_job_url(raw_url: str) -> str:
    parts = urlsplit(urljoin("https://www.topcv.vn/", raw_url.strip()))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def is_topcv_access_blocked(title: str, page_source: str) -> bool:
    visible_text = BeautifulSoup(page_source, "html.parser").get_text(" ", strip=True)[:2000].casefold()
    page_title = title.casefold()
    markers = ("just a moment", "attention required", "access denied", "403 forbidden", "verify you are human", "checking your browser")
    return any(m in page_title or m in visible_text for m in markers)


def fetch_soup_clean(url: str, wait_seconds: float = 1.5, driver=None) -> Optional["BeautifulSoup"]:
    own_driver = driver is None
    if own_driver:
        try:
            driver = get_thread_driver()
            own_driver = False
        except Exception:
            driver = create_headless_driver()

    try:
        driver.set_page_load_timeout(20)
        try:
            driver.get(url)
        except Exception as e:
            logger.warning(f"Trang chưa tải hoàn chỉnh ({url}): {e}")
        time.sleep(wait_seconds)
        page_source, title = driver.page_source, driver.title or ""
        if is_topcv_access_blocked(title, page_source):
            raise TopCVAccessBlockedError(f"TopCV đang chặn hoặc yêu cầu xác minh khi tải {url}; dừng để tránh gửi thêm yêu cầu.")
        return BeautifulSoup(page_source, "html.parser")
    except TopCVAccessBlockedError:
        raise
    except Exception as e:
        logger.warning(f"Lỗi khi tải URL {url}: {e}")
        return None
    finally:
        if own_driver:
            try:
                driver.quit()
            except Exception:
                pass


def build_job_record_from_soup(
    cand: Dict[str, Any],
    jd_soup: Optional["BeautifulSoup"],
    script_date_str: str,
    card_soup: Optional["BeautifulSoup"] = None,
) -> Optional[Dict[str, Any]]:
    title = cand["title"]
    detail_loc, detail_exp, detail_size, jd_text = cand["loc_raw"], cand["exp_raw"], cand.get("company_size_raw"), ""

    if jd_soup:
        for block in jd_soup.select(".box-job-information-detail-item"):
            h = block.select_one(".box-job-information-detail-item__title--title, h2, h3")
            h_title = h.get_text(strip=True).lower() if h else ""
            if any(k in h_title for k in ("địa điểm", "location", "address")):
                detail_loc = block.get_text(separator=" ", strip=True)
            elif any(k in h_title for k in ("yêu cầu", "mô tả", "requirement", "kỹ năng")):
                jd_text += " " + block.get_text(separator=" ", strip=True)
        if exp_tag := jd_soup.select_one(".job-tags__group"):
            detail_exp = f"{detail_exp} {exp_tag.get_text(strip=True)}"
        if not detail_size:
            if scale_elem := jd_soup.select_one(".company-scale .company-value, .company-scale"):
                detail_size = scale_elem.get_text(" ", strip=True)

    tech_stack = extract_skills_from_jd(jd_soup, title) if jd_soup else ""
    if not tech_stack and card_soup is not None:
        tech_stack = extract_skills_from_listing_card(card_soup, title)
    if not tech_stack or not tech_stack.strip():
        return None

    level_raw = ""
    if jd_soup:
        for sec in jd_soup.select(".box-general-group-info, .box-info-job-item"):
            lbl_el = sec.select_one(".box-general-group-info-title, .title")
            val_el = sec.select_one(".box-general-group-info-value, .value")
            if lbl_el and val_el and "cấp bậc" in lbl_el.get_text(" ", strip=True).lower():
                level_raw = val_el.get_text(" ", strip=True)
                break

    exp_years, exp_known = _extract_experience_info(detail_exp, title, jd_text)
    return _build_job_record(
        title=title,
        tech_stack=tech_stack,
        location=parse_location(detail_loc or cand["loc_raw"]),
        company_name=cand["company_name"],
        company_size=parse_company_size_tier(detail_size, cand["company_name"]),
        experience_years=exp_years,
        salary_min=cand["salary_min"],
        salary_max=cand["salary_max"],
        salary_mean=cand["salary_mean"],
        posted_date=cand["posted_date"],
        script_date=script_date_str,
        job_url=cand["job_url"],
        exp_years_known=exp_known,
        level_raw=level_raw,
    )


def extract_listing_candidates_from_soup(
    soup: "BeautifulSoup",
    seen_urls: set,
    skipped_urls: set,
    checked_urls: set,
    target_rows: Optional[int] = None,
) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    for card in soup.select(".job-item-search-result, .job-item-2, .job-item, .box-item"):
        if target_rows is not None and len(seen_urls) >= target_rows:
            break
        title_elem = card.select_one(".title a, h3 a, a.job-title, .job-item-title a, a[class*='title']")
        if not title_elem:
            continue
        title = title_elem.get_text(strip=True)
        if not is_valid_it_job(title):
            continue
        clean_url = normalize_topcv_job_url(title_elem.get("href", ""))
        if not clean_url or clean_url in seen_urls or clean_url in skipped_urls or clean_url in checked_urls:
            continue
        checked_urls.add(clean_url)

        sal_elem = card.select_one(".salary, .title-salary, .job-salary, .badge-salary")
        s_min, s_max, s_mean = parse_salary_range(sal_elem.get_text(strip=True) if sal_elem else "")
        if s_mean is None:
            continue

        comp_elem = card.select_one(".company a, a.company, .company-name, .job-item-company a")
        exp_elem = card.select_one(".exp, .experience, .info-exp, .job-item-exp")
        loc_elem = card.select_one(".location, .address, .info-location, .job-item-location")
        candidates.append({
            "title": title,
            "company_name": comp_elem.get_text(strip=True) if comp_elem else "Chưa xác định",
            "salary_min": s_min if s_min is not None else s_mean,
            "salary_max": s_max if s_max is not None else s_mean,
            "salary_mean": s_mean,
            "exp_raw": exp_elem.get_text(strip=True) if exp_elem else "",
            "loc_raw": loc_elem.get_text(separator=", ", strip=True) if loc_elem else "",
            "posted_date": parse_posted_date_topcv(card.get_text(separator=" ", strip=True)),
            "job_url": clean_url,
            "_card_soup": card,
        })
    return candidates


def extract_standalone_jd_candidate(jd_soup: "BeautifulSoup", fallback_name: str) -> Optional[Dict[str, Any]]:
    title_elem = jd_soup.select_one("h1, .job-detail__info--title, .title-job")
    if not title_elem:
        return None
    title = title_elem.get_text(" ", strip=True)
    if not title or not is_valid_it_job(title):
        return None

    canonical_elem = jd_soup.select_one("link[rel='canonical'], meta[property='og:url']")
    raw_url = ((canonical_elem.get("href") or canonical_elem.get("content") or "").strip()) if canonical_elem else ""
    clean_url = normalize_topcv_job_url(raw_url) if raw_url else f"local-html://{fallback_name}"

    salary_raw, loc_raw, exp_raw = "", "", ""
    for sec in jd_soup.select(".job-detail__info--section, .box-info-job-item"):
        lbl = sec.select_one(".job-detail__info--section-content-title, .title")
        val_el = sec.select_one(".job-detail__info--section-content-value, .value")
        label = lbl.get_text(" ", strip=True).lower() if lbl else ""
        val = val_el.get_text(" ", strip=True) if val_el else ""
        if "lương" in label or "salary" in label:
            salary_raw = val
        elif "địa điểm" in label or "location" in label:
            loc_raw = val
        elif "kinh nghiệm" in label or "experience" in label:
            exp_raw = val

    if not salary_raw:
        sal_elem = jd_soup.select_one(".salary, .title-salary, .job-salary, .box-info-job .salary")
        salary_raw = sal_elem.get_text(" ", strip=True) if sal_elem else ""

    s_min, s_max, s_mean = parse_salary_range(salary_raw)
    if s_mean is None:
        return None

    comp_elem = jd_soup.select_one(".company-name-label a, .company-title, .job-detail__company--information-item a, .company-name")
    scale_elem = jd_soup.select_one(".company-scale .company-value, .company-scale")
    date_elem = jd_soup.select_one(".job-detail__info--deadline, .box-info-job")
    return {
        "title": title,
        "company_name": comp_elem.get_text(" ", strip=True) if comp_elem else "Chưa xác định",
        "company_size_raw": scale_elem.get_text(" ", strip=True) if scale_elem else None,
        "salary_min": s_min if s_min is not None else s_mean,
        "salary_max": s_max if s_max is not None else s_mean,
        "salary_mean": s_mean,
        "exp_raw": exp_raw,
        "loc_raw": loc_raw,
        "posted_date": parse_posted_date_topcv(date_elem.get_text(" ", strip=True) if date_elem else ""),
        "job_url": clean_url,
    }


def fetch_and_parse_jd_candidate(cand: Dict[str, Any], script_date_str: str) -> Optional[Dict[str, Any]]:
    driver = get_thread_driver()
    jd_soup = fetch_soup_clean(cand["job_url"], wait_seconds=1.0, driver=driver)
    return build_job_record_from_soup(cand, jd_soup, script_date_str)


def crawl_from_saved_html(
    html_dir: str,
    target_rows: int = 1000,
    output_filename: str = "raw_jobs.csv",
    overwrite: bool = False,
) -> List[Dict[str, Any]]:
    """Đọc và trích xuất dữ liệu IT từ các trang HTML TopCV đã lưu ngoại tuyến (--html-dir)."""
    if not os.path.isdir(html_dir):
        logger.error(f"Không tìm thấy thư mục HTML đã lưu: {html_dir}")
        return []

    out_path = os.path.join(RAW_DATA_DIR, output_filename)
    os.makedirs(RAW_DATA_DIR, exist_ok=True)
    seen_urls = load_seen_urls(out_path, output_filename, overwrite)
    skipped_urls, checked_urls = set(), set()
    script_date_str = datetime.now().strftime("%Y-%m-%d")
    jobs: List[Dict[str, Any]] = []

    html_files = [
        os.path.join(root, fname)
        for root, _, files in os.walk(html_dir)
        for fname in sorted(files)
        if fname.lower().endswith((".html", ".htm"))
    ]
    if not html_files:
        logger.warning(f"Không tìm thấy file .html hoặc .htm nào trong '{html_dir}'.")
        return []

    logger.info(f"📂 Tìm thấy {len(html_files)} file HTML trong '{html_dir}'. Đang phân tích ngoại tuyến...")
    listing_soups: List[Tuple[str, BeautifulSoup]] = []
    saved_jd_by_url: Dict[str, BeautifulSoup] = {}
    standalone_jds: List[Tuple[str, BeautifulSoup]] = []

    for fpath in html_files:
        try:
            with open(fpath, mode="r", encoding="utf-8", errors="ignore") as f:
                soup = BeautifulSoup(f.read(), "html.parser")
        except Exception as e:
            logger.warning(f"Không thể đọc file '{fpath}': {e}")
            continue

        if soup.select(".job-item-search-result, .job-item-2, .job-item, .box-item"):
            listing_soups.append((fpath, soup))
        elif soup.select_one(".box-job-information-detail-item, .job-detail__info--title, .required-tag"):
            standalone_jds.append((fpath, soup))
            if canonical_elem := soup.select_one("link[rel='canonical'], meta[property='og:url']"):
                raw_u = (canonical_elem.get("href") or canonical_elem.get("content") or "").strip()
                if raw_u:
                    saved_jd_by_url[normalize_topcv_job_url(raw_u)] = soup

    for _, soup in listing_soups:
        if len(seen_urls) >= target_rows:
            break
        for cand in extract_listing_candidates_from_soup(soup, seen_urls, skipped_urls, checked_urls, target_rows):
            record = build_job_record_from_soup(cand, saved_jd_by_url.get(cand["job_url"]), script_date_str, card_soup=cand.get("_card_soup"))
            if not _record_and_stream(record, seen_urls, jobs, out_path, target_rows):
                skipped_urls.add(cand["job_url"])

    for fpath, jd_soup in standalone_jds:
        if len(seen_urls) >= target_rows:
            break
        cand = extract_standalone_jd_candidate(jd_soup, os.path.basename(fpath))
        if cand and cand["job_url"] not in seen_urls and cand["job_url"] not in skipped_urls:
            record = build_job_record_from_soup(cand, jd_soup, script_date_str)
            if not _record_and_stream(record, seen_urls, jobs, out_path, target_rows):
                skipped_urls.add(cand["job_url"])

    return jobs


def crawl_topcv_automated(
    max_pages: int = 50,
    target_rows: int = 1000,
    output_filename: str = "raw_jobs.csv",
    overwrite: bool = False,
    workers: int = 3,
) -> List[Dict[str, Any]]:
    """Cào trực tiếp TopCV bằng Selenium đa luồng (tự dừng ngay khi gặp trang chặn truy cập)."""
    if not HAS_SELENIUM:
        logger.error(f"Chưa cài đặt đủ thư viện cần thiết: {IMPORT_ERROR_MSG}")
        return []

    jobs: List[Dict[str, Any]] = []
    out_path = os.path.join(RAW_DATA_DIR, output_filename)
    seen_urls = load_seen_urls(out_path, output_filename, overwrite)
    skipped_urls, checked_urls = set(), set()
    script_date_str = datetime.now().strftime("%Y-%m-%d")

    logger.info(f"🚀 BẮT ĐẦU CÀO TOPCV ĐA LUỒNG ({workers} Workers): Đang có {len(seen_urls)} dòng -> Mục tiêu: {target_rows} dòng có lương số học.")

    try:
        source_blocked = False
        for query_name, url_template in SEARCH_QUERIES:
            if len(seen_urls) >= target_rows or source_blocked:
                break
            logger.info(f"\n{'='*60}\n🔍 CHUYỂN SANG NGUỒN TÌM KIẾM: [{query_name}]\n{'='*60}")
            seen_page_signatures = set()

            for page in range(1, max_pages + 1):
                if len(seen_urls) >= target_rows:
                    break
                search_url = build_topcv_search_page_url(url_template, page)
                logger.info(f"[{query_name} - Trang {page}] Đang quét: {search_url}")

                search_driver = create_headless_driver()
                try:
                    soup = fetch_soup_clean(search_url, wait_seconds=2.0, driver=search_driver)
                except TopCVAccessBlockedError as e:
                    logger.error(str(e))
                    source_blocked = True
                    break
                finally:
                    try:
                        search_driver.quit()
                    except Exception:
                        pass

                cards = soup.select(".job-item-search-result, .job-item-2, .job-item, .box-item") if soup else []
                if not cards:
                    break

                page_urls = {
                    normalize_topcv_job_url(el.get("href", ""))
                    for card in cards
                    if (el := card.select_one(".title a, h3 a, a.job-title, .job-item-title a, a[class*='title']")) and el.get("href", "").strip()
                }
                if not page_urls:
                    break
                page_sig = tuple(sorted(page_urls))
                if page_sig in seen_page_signatures:
                    logger.warning(f"[{query_name} - Trang {page}] Kết quả trùng trang trước; dừng phân trang cho từ khóa này.")
                    break
                seen_page_signatures.add(page_sig)

                page_candidates = extract_listing_candidates_from_soup(soup, seen_urls, skipped_urls, checked_urls, target_rows)
                for c in page_candidates:
                    c.pop("_card_soup", None)
                if not page_candidates:
                    continue

                page_new_count = 0
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    future_to_cand = {ex.submit(fetch_and_parse_jd_candidate, c, script_date_str): c for c in page_candidates}
                    for fut in as_completed(future_to_cand):
                        if len(seen_urls) >= target_rows:
                            break
                        cand = future_to_cand[fut]
                        try:
                            if _record_and_stream(fut.result(), seen_urls, jobs, out_path, target_rows):
                                page_new_count += 1
                            else:
                                skipped_urls.add(cand["job_url"])
                        except TopCVAccessBlockedError as e:
                            logger.error(str(e))
                            source_blocked = True
                            for pending in future_to_cand:
                                pending.cancel()
                            break
                        except Exception as e:
                            skipped_urls.add(cand["job_url"])
                            logger.warning(f"Lỗi khi xử lý tin {cand['job_url']}: {e}")

                if source_blocked:
                    break
                if page_new_count > 0:
                    save_raw_data(jobs, filename=output_filename, overwrite=False)
                time.sleep(0.5)
    finally:
        close_all_drivers()

    return jobs


# ==============================================================================
# CÁC NGUỒN THU THẬP IT CÔNG KHAI QUA API & HTML (HTTP REQUESTS)
# ==============================================================================
def crawl_vietnamworks_api(seen_urls: set, jobs: List[Dict[str, Any]], out_path: str, target_rows: int, script_date_str: str) -> int:
    """Thu thập việc làm IT từ Search API công khai của VietnamWorks."""
    if not HAS_HTTP_DEPS or len(seen_urls) >= target_rows:
        return 0

    api_url = "https://ms.vietnamworks.com/job-search/v1.0/search"
    headers = {**HTTP_HEADERS, "Content-Type": "application/json", "Origin": "https://www.vietnamworks.com", "Referer": "https://www.vietnamworks.com/"}
    search_configs = [(5, False), (9, True), (22, True), (10, True), (7, True)]
    added = 0
    logger.info("\n" + "=" * 60 + "\n🔍 NGUỒN API: [VietnamWorks - Công nghệ Thông tin]\n" + "=" * 60)

    for jf_id, require_it_title in search_configs:
        for page in range(40):
            if len(seen_urls) >= target_rows:
                return added
            payload = {
                "userId": 0, "query": "", "ranges": [], "order": [], "hitsPerPage": 50, "page": page,
                "filter": [{"field": "jobFunction", "value": json.dumps([{"parentId": jf_id, "childrenIds": [-1]}])}],
            }
            try:
                resp = requests.post(api_url, json=payload, headers=headers, timeout=15)
                data = resp.json().get("data") or [] if resp.status_code == 200 else []
            except Exception as e:
                logger.warning(f"VietnamWorks API lỗi trang {page}: {e}")
                break
            if not data:
                break

            for d in data:
                if len(seen_urls) >= target_rows:
                    return added
                title = (d.get("jobTitle") or "").strip()
                if not title or not is_valid_it_job(title) or (require_it_title and not IT_TITLE_HINT_RE.search(title)):
                    continue
                canonical = (d.get("canonical") or "").strip()
                job_url = f"https://www.vietnamworks.com/{canonical.lstrip('/')}" if canonical else f"https://www.vietnamworks.com/viec-lam-{d.get('jobId')}-jv"
                if job_url in seen_urls:
                    continue
                s_min, s_max, s_mean = _normalize_numeric_salary(d.get("salaryMin"), d.get("salaryMax"), d.get("salaryCurrency") or "VND")
                if s_mean is None:
                    continue

                raw_tags = [s.get("skillName", "") for s in (d.get("skills") or []) if isinstance(s, dict)]
                jd_text = f"{d.get('jobRequirement') or ''} {d.get('jobDescription') or ''}"
                tech_stack = extract_skills_from_text_and_tags(raw_tags, jd_text, title)
                if not tech_stack:
                    continue

                locs = [w.get("cityNameVI") or w.get("cityName") or "" for w in (d.get("workingLocations") or []) if isinstance(w, dict)]
                yoe = d.get("yearsOfExperience")
                if yoe is not None and str(yoe).strip() != "" and 0 <= float(yoe) <= 15:
                    exp_years, exp_known = round(float(yoe), 1), True
                else:
                    exp_years, exp_known = _extract_experience_info("", title, jd_text)
                company_name = (d.get("companyName") or "Chưa xác định").strip()
                approved = (d.get("approvedOn") or "")[:10]
                level_raw = d.get("jobLevelVI") or d.get("jobLevel") or ""
                record = _build_job_record(
                    title=title,
                    tech_stack=tech_stack,
                    location=parse_location(", ".join(locs) or d.get("address") or ""),
                    company_name=company_name,
                    company_size=parse_company_size_tier(d.get("companySize"), company_name),
                    experience_years=exp_years,
                    salary_min=s_min,
                    salary_max=s_max,
                    salary_mean=s_mean,
                    posted_date=approved if re.match(r"^\d{4}-\d{2}-\d{2}$", approved) else script_date_str,
                    script_date=script_date_str,
                    job_url=job_url,
                    exp_years_known=exp_known,
                    level_raw=level_raw,
                )
                if _record_and_stream(record, seen_urls, jobs, out_path, target_rows):
                    added += 1
    return added


def crawl_topdev_api(seen_urls: set, jobs: List[Dict[str, Any]], out_path: str, target_rows: int, script_date_str: str) -> int:
    """Thu thập việc làm IT từ API công khai của TopDev."""
    if not HAS_HTTP_DEPS or len(seen_urls) >= target_rows:
        return 0

    endpoints = (
        "https://api.topdev.vn/td/v2/jobs?fields%5Bjob%5D=id,title,salary,company,skills_arr,addresses,experiences_arr,detail_url,published&fields%5Bcompany%5D=id,display_name,company_size&locale=vi_VN&page={page}",
        "https://api.topdev.vn/td/v2/jobs?fields%5Bjob%5D=id,title,salary,company,skills_arr,addresses,experiences_arr,detail_url,published&fields%5Bcompany%5D=id,display_name,company_size&keyword=it&locale=vi_VN&page={page}",
    )
    added = 0
    logger.info("\n" + "=" * 60 + "\n🔍 NGUỒN API: [TopDev - Việc làm IT]\n" + "=" * 60)

    for tpl in endpoints:
        for page in range(1, 50):
            if len(seen_urls) >= target_rows:
                return added
            try:
                resp = requests.get(tpl.format(page=page), headers=HTTP_HEADERS, timeout=12)
                data = resp.json().get("data") or [] if resp.status_code == 200 else []
            except Exception as e:
                logger.warning(f"TopDev API lỗi trang {page}: {e}")
                break
            if not data:
                break

            for j in data:
                if len(seen_urls) >= target_rows:
                    return added
                title = (j.get("title") or "").strip()
                sal = j.get("salary") or {}
                if not title or not is_valid_it_job(title) or str(sal.get("is_negotiable")) != "0":
                    continue
                s_min, s_max, s_mean = _normalize_numeric_salary(sal.get("min_filter"), sal.get("max_filter"), "VND")
                raw_url = (j.get("detail_url") or f"https://topdev.vn/viec-lam/{j.get('id')}").split("?")[0]
                if s_mean is None or raw_url in seen_urls:
                    continue

                tech_stack = extract_skills_from_text_and_tags(j.get("skills_arr") or [], "", title)
                if not tech_stack:
                    continue

                comp = j.get("company") or {}
                company_name = (comp.get("display_name") or "Chưa xác định").strip()
                addr = j.get("addresses") or {}
                loc_raw = ", ".join(addr.get("address_region_array") or []) or str(addr.get("address_region_list") or "")
                exp_years, exp_known = _extract_experience_info(" ".join(j.get("experiences_arr") or []), title)
                pub = (j.get("published") or {}).get("date") or ""
                record = _build_job_record(
                    title=title,
                    tech_stack=tech_stack,
                    location=parse_location(loc_raw),
                    company_name=company_name,
                    company_size=parse_company_size_tier(comp.get("company_size"), company_name),
                    experience_years=exp_years,
                    salary_min=s_min,
                    salary_max=s_max,
                    salary_mean=s_mean,
                    posted_date=parse_posted_date_topcv(pub) if pub else script_date_str,
                    script_date=script_date_str,
                    job_url=raw_url,
                    exp_years_known=exp_known,
                )
                if _record_and_stream(record, seen_urls, jobs, out_path, target_rows):
                    added += 1
    return added


def _extract_glints_province(job_obj: Dict[str, Any]) -> str:
    """Ưu tiên cấp Tỉnh/Thành phố (level 2 / Province) từ location.parents của Glints."""
    loc = job_obj.get("location") or {}
    if isinstance(loc, dict):
        for p in (loc.get("parents") or []):
            if isinstance(p, dict) and (p.get("level") == 2 or p.get("administrativeLevelName") == "Province"):
                if name := (p.get("formattedName") or p.get("name")):
                    return parse_location(name)
        if name := (loc.get("formattedName") or loc.get("name")):
            return parse_location(name)
    return parse_location((job_obj.get("city") or {}).get("name") or "")


def _glints_company_size_to_tier(raw_size: Optional[str], company_name: str) -> str:
    if raw_size:
        s = str(raw_size).upper()
        for tokens, tier in (
            (("LESS_THAN_50", "1_TO_50"), "Small"),
            (("51_TO_200", "50_TO_100", "101_TO_300"), "Medium"),
            (("501_TO_1000", "201_TO_500"), "Large"),
            (("MORE_THAN_1000", "1001"), "Very Large"),
        ):
            if any(tok in s for tok in tokens):
                return tier
    return parse_company_size_tier(raw_size, company_name)


def crawl_glints_it(seen_urls: set, jobs: List[Dict[str, Any]], out_path: str, target_rows: int, script_date_str: str, workers: int = 6) -> int:
    """Thu thập việc làm IT từ Glints Việt Nam qua __NEXT_DATA__ và đọc JD dự phòng."""
    if not HAS_HTTP_DEPS or len(seen_urls) >= target_rows:
        return 0

    logger.info("\n" + "=" * 60 + "\n🔍 NGUỒN DỮ LIỆU IT: [Glints Việt Nam]\n" + "=" * 60)
    keywords = (
        "developer", "software", "backend", "frontend", "fullstack", "engineer", "python", "java",
        "devops", "tester", "qa", "mobile", "data", "flutter", "react", "nodejs", ".net", "php",
        "golang", "android", "ios", "cloud", "ai", "it", "sql", "aws", "docker", "typescript",
        "angular", "vuejs", "c#", "c++", "laravel", "spring", "django", "security", "erp", "sap",
        "embedded", "system", "network", "database", "lập trình", "công nghệ thông tin",
    )

    def _next_data(url: str) -> Dict[str, Any]:
        soup = _http_get_soup(url)
        nd = soup.select_one("#__NEXT_DATA__") if soup else None
        return json.loads(nd.string) if (nd and nd.string) else {}

    def _collect_kw(kw: str) -> List[Dict[str, Any]]:
        collected: List[Dict[str, Any]] = []
        for page in range(1, 16):
            try:
                ij = _next_data(f"https://glints.com/vn/opportunities/jobs/explore?keyword={kw}&country=VN&locationName=Vietnam&page={page}").get("props", {}).get("pageProps", {}).get("initialJobs", {})
                items = ij.get("jobsInPage") or []
            except Exception:
                break
            if not items:
                break
            collected.extend(items)
            if not ij.get("hasMore"):
                break
        return collected

    all_items: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for items in ex.map(_collect_kw, keywords):
            all_items.extend(items)

    added, pending_jd, seen_pending = 0, [], set()
    for j in all_items:
        if len(seen_urls) >= target_rows:
            return added
        jid = j.get("id")
        job_url = f"https://glints.com/vn/opportunities/jobs/{jid}" if jid else ""
        title = (j.get("title") or "").strip()
        sals = j.get("salaries") or []
        if not jid or job_url in seen_urls or job_url in seen_pending or not title or not is_valid_it_job(title) or not sals:
            continue

        s0 = sals[0]
        s_min, s_max, s_mean = _normalize_numeric_salary(
            s0.get("minAmount"), s0.get("maxAmount"), s0.get("CurrencyCode") or "VND",
            is_yearly=(str(s0.get("salaryMode") or "").upper() == "YEAR"),
        )
        if s_mean is None:
            continue

        cat_name = ((j.get("hierarchicalJobCategory") or {}).get("name") or "")
        raw_tags = [(sk.get("skill") or {}).get("name", "") for sk in (j.get("skills") or []) if isinstance(sk, dict)]
        tech_stack = extract_skills_from_text_and_tags(raw_tags, cat_name, title)
        mn_exp, mx_exp = j.get("minYearsOfExperience"), j.get("maxYearsOfExperience")
        t_lower = title.lower()
        if any(k in t_lower for k in ("intern", "thực tập", "trainee", "fresher")):
            exp_years, exp_known = 0.0, True
        elif (
            mn_exp is not None
            and 0 <= float(mn_exp) <= 15
            and (mx_exp is None or 0 <= float(mx_exp) <= 15)
        ):
            exp_years = round((float(mn_exp) + float(mx_exp)) / 2, 1) if mx_exp is not None else round(float(mn_exp), 1)
            exp_known = True
        else:
            exp_years, exp_known = _extract_experience_info("", title)

        location = _extract_glints_province(j)
        comp_obj = j.get("company") or {}
        company_name = (comp_obj.get("name") or "Chưa xác định").strip()
        comp_size_raw = comp_obj.get("size")
        created = (j.get("createdAt") or "")[:10]
        posted_date = created if re.match(r"^\d{4}-\d{2}-\d{2}$", created) else script_date_str

        if tech_stack:
            record = _build_job_record(
                title=title, tech_stack=tech_stack, location=location, company_name=company_name,
                company_size=_glints_company_size_to_tier(comp_size_raw, company_name), experience_years=exp_years,
                salary_min=s_min, salary_max=s_max, salary_mean=s_mean,
                posted_date=posted_date, script_date=script_date_str, job_url=job_url, exp_years_known=exp_known,
            )
            if _record_and_stream(record, seen_urls, jobs, out_path, target_rows):
                added += 1
        elif IT_TITLE_HINT_RE.search(f"{title} {cat_name}"):
            seen_pending.add(job_url)
            pending_jd.append({
                "title": title, "cat_name": cat_name, "raw_tags": raw_tags, "location": location,
                "company_name": company_name, "comp_size_raw": comp_size_raw,
                "experience_years": exp_years, "exp_known": exp_known, "salary_min": s_min,
                "salary_max": s_max, "salary_mean": s_mean, "posted_date": posted_date, "job_url": job_url,
            })

    def _resolve_glints_jd(info: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        data = _next_data(info["job_url"]).get("props", {}).get("pageProps", {}).get("initialData", {}).get("data", {})
        desc_raw = data.get("descriptionJsonString") or ""
        try:
            jd_text = " ".join(b.get("text", "") for b in (json.loads(desc_raw).get("blocks") or []) if isinstance(b, dict))
        except Exception:
            jd_text = desc_raw
        tech_stack = extract_skills_from_text_and_tags(info["raw_tags"], f"{info['cat_name']} {jd_text}", info["title"])
        if not tech_stack:
            return None
        exp_years, exp_known = (
            _extract_experience_info("", info["title"], jd_text)
            if (not info["exp_known"] and jd_text)
            else (info["experience_years"], info["exp_known"])
        )
        comp_size = (data.get("company") or {}).get("size") or info.get("comp_size_raw")
        return _build_job_record(
            title=info["title"], tech_stack=tech_stack, location=info["location"],
            company_name=info["company_name"], company_size=_glints_company_size_to_tier(comp_size, info["company_name"]),
            experience_years=exp_years, salary_min=info["salary_min"], salary_max=info["salary_max"],
            salary_mean=info["salary_mean"], posted_date=info["posted_date"], script_date=script_date_str,
            job_url=info["job_url"], exp_years_known=exp_known,
        )

    if pending_jd and len(seen_urls) < target_rows:
        added += _resolve_jds_concurrently(pending_jd[:800], _resolve_glints_jd, seen_urls, jobs, out_path, target_rows, workers)
    return added


def crawl_careerviet_it(seen_urls: set, jobs: List[Dict[str, Any]], out_path: str, target_rows: int, script_date_str: str, workers: int = 6) -> int:
    """Thu thập việc làm IT từ CareerViet (CNTT Phần mềm & Phần cứng/Mạng)."""
    if not HAS_HTTP_DEPS or len(seen_urls) >= target_rows:
        return 0

    logger.info("\n" + "=" * 60 + "\n🔍 NGUỒN WEB: [CareerViet - CNTT Phần mềm & Mạng]\n" + "=" * 60)
    templates = (
        ("https://careerviet.vn/viec-lam/cntt-phan-mem-c1-trang-{page}-vi.html", False, 12),
        ("https://careerviet.vn/viec-lam/cntt-phan-cung-mang-c63-trang-{page}-vi.html", False, 10),
        ("https://careerviet.vn/viec-lam/it-k-trang-{page}-vi.html", True, 20),
        ("https://careerviet.vn/viec-lam/developer-k-trang-{page}-vi.html", True, 15),
        ("https://careerviet.vn/viec-lam/lap-trinh-k-trang-{page}-vi.html", True, 15),
        ("https://careerviet.vn/viec-lam/data-k-trang-{page}-vi.html", True, 12),
        ("https://careerviet.vn/viec-lam/software-k-trang-{page}-vi.html", True, 12),
        ("https://careerviet.vn/viec-lam/tester-k-trang-{page}-vi.html", True, 10),
    )

    def _fetch_list(args: Tuple[str, bool, int]) -> List[Dict[str, Any]]:
        tpl, require_it_title, page = args
        try:
            soup = _http_get_soup(tpl.format(page=page))
        except Exception:
            return []
        if not soup:
            return []
        found: List[Dict[str, Any]] = []
        for card in soup.select(".job-item"):
            a = card.select_one(".job_link")
            if not a:
                continue
            title = a.get_text(" ", strip=True)
            if not is_valid_it_job(title) or (require_it_title and not IT_TITLE_HINT_RE.search(title)):
                continue
            href = (a.get("href") or "").split("?")[0]
            href = ("https://careerviet.vn" + href) if href.startswith("/") else href
            sal_el = card.select_one(".salary")
            s_min, s_max, s_mean = parse_salary_range(sal_el.get_text(" ", strip=True) if sal_el else "")
            if not href or href in seen_urls or s_mean is None:
                continue
            comp_el, loc_el, time_el = card.select_one(".company-name"), card.select_one(".location"), card.select_one(".time time, .time")
            found.append({
                "title": title,
                "company_name": comp_el.get_text(" ", strip=True) if comp_el else "Chưa xác định",
                "loc_raw": loc_el.get_text(", ", strip=True) if loc_el else "",
                "posted_raw": time_el.get_text(" ", strip=True) if time_el else "",
                "salary_min": s_min, "salary_max": s_max, "salary_mean": s_mean, "job_url": href,
            })
        return found

    candidates: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for items in ex.map(_fetch_list, [(tpl, req, p) for tpl, req, max_p in templates for p in range(1, max_p + 1)]):
            for c in items:
                candidates.setdefault(c["job_url"], c)

    def _fetch_jd(cand: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        sj = _http_get_soup(cand["job_url"])
        if not sj:
            return None
        jd_text = " ".join(el.get_text(" ", strip=True) for el in sj.select(".detail-row, .job-detail-content, .content_fck"))
        raw_tags = [el.get_text(" ", strip=True) for el in sj.select(".job-tags a, .tag a")]
        tech_stack = extract_skills_from_text_and_tags(raw_tags, jd_text, cand["title"])
        if not tech_stack:
            return None
        exp_raw, level_raw, posted_date = "", "", parse_posted_date_topcv(cand["posted_raw"])
        for li in sj.select(".detail-box li"):
            txt = li.get_text(" ", strip=True)
            low = txt.lower()
            if "kinh nghiệm" in low:
                exp_raw = txt
            elif "cấp bậc" in low:
                level_raw = txt
            elif "ngày cập nhật" in low:
                posted_date = parse_posted_date_topcv(txt)
        size_raw = None
        if m_sz := re.search(r"Quy mô(?:\s*công ty)?\s*[:|]?\s*([^\n|]{2,40})", sj.get_text(" ", strip=True), re.IGNORECASE):
            size_raw = m_sz.group(1)
        exp_years, exp_known = _extract_experience_info(exp_raw, cand["title"], jd_text)
        return _build_job_record(
            title=cand["title"], tech_stack=tech_stack, location=parse_location(cand["loc_raw"]),
            company_name=cand["company_name"], company_size=parse_company_size_tier(size_raw, cand["company_name"]),
            experience_years=exp_years, salary_min=cand["salary_min"], salary_max=cand["salary_max"],
            salary_mean=cand["salary_mean"], posted_date=posted_date, script_date=script_date_str,
            job_url=cand["job_url"], exp_years_known=exp_known, level_raw=level_raw,
        )

    return _resolve_jds_concurrently(candidates.values(), _fetch_jd, seen_urls, jobs, out_path, target_rows, workers)


def crawl_123job_it(seen_urls: set, jobs: List[Dict[str, Any]], out_path: str, target_rows: int, script_date_str: str, workers: int = 6) -> int:
    """Thu thập việc làm CNTT & IT Phần mềm từ 123job."""
    if not HAS_HTTP_DEPS or len(seen_urls) >= target_rows:
        return 0

    logger.info("\n" + "=" * 60 + "\n🔍 NGUỒN WEB: [123job - Công nghệ Thông tin]\n" + "=" * 60)
    templates = (
        ("https://123job.vn/viec-lam-it-phan-mem?page={page}", 35),
        ("https://123job.vn/viec-lam-cong-nghe-thong-tin?page={page}", 35),
        ("https://123job.vn/viec-lam-lap-trinh-vien?page={page}", 20),
        ("https://123job.vn/viec-lam-tester?page={page}", 15),
        ("https://123job.vn/viec-lam-quan-tri-mang?page={page}", 15),
        ("https://123job.vn/viec-lam-ky-su-phan-mem?page={page}", 15),
        ("https://123job.vn/viec-lam-it-helpdesk?page={page}", 15),
        ("https://123job.vn/viec-lam-java?page={page}", 15),
        ("https://123job.vn/tuyen-dung?q=python&page={page}", 12),
        ("https://123job.vn/tuyen-dung?q=backend&page={page}", 12),
        ("https://123job.vn/tuyen-dung?q=frontend&page={page}", 12),
        ("https://123job.vn/tuyen-dung?q=fullstack&page={page}", 12),
        ("https://123job.vn/tuyen-dung?q=developer&page={page}", 15),
        ("https://123job.vn/tuyen-dung?q=devops&page={page}", 10),
        ("https://123job.vn/tuyen-dung?q=.net&page={page}", 10),
        ("https://123job.vn/tuyen-dung?q=data&page={page}", 10),
    )

    def _fetch_list(args: Tuple[str, int]) -> List[Dict[str, Any]]:
        tpl, page = args
        try:
            soup = _http_get_soup(tpl.format(page=page))
        except Exception:
            return []
        if not soup:
            return []
        found: List[Dict[str, Any]] = []
        for card in soup.select(".relative.flex.items-start.gap-3"):
            a = card.find("a", href=True)
            if not a or "/viec-lam/" not in a["href"]:
                continue
            title = a.get_text(" ", strip=True)
            href = a["href"].split("#")[0].split("?")[0]
            if not href or href in seen_urls or not is_valid_it_job(title) or not IT_TITLE_HINT_RE.search(title):
                continue
            txt = card.get_text(" | ", strip=True)
            sal_m = re.search(r"(\d[\d.,\s-]*?(?:triệu|tr|usd|\$)[^\n|]*)", txt, re.I)
            s_min, s_max, s_mean = parse_salary_range(sal_m.group(1) if sal_m else "")
            if s_mean is None:
                continue
            parts = [p.strip() for p in txt.split("|") if p.strip()]
            company_name = parts[1] if len(parts) > 1 and "triệu" not in parts[1].lower() else "Chưa xác định"
            loc_token = next((p for p in parts[1:] if len(p) <= 60 and parse_location(p) not in ("Khác", "Chưa xác định")), "")
            found.append({
                "title": title, "company_name": company_name, "loc_raw": loc_token, "card_text": txt,
                "salary_min": s_min, "salary_max": s_max, "salary_mean": s_mean, "job_url": href,
            })
        return found

    candidates: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for items in ex.map(_fetch_list, [(tpl, p) for tpl, max_p in templates for p in range(1, max_p + 1)]):
            for c in items:
                candidates.setdefault(c["job_url"], c)

    def _fetch_jd(cand: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        sj = _http_get_soup(cand["job_url"])
        if not sj:
            return None
        jd_text, skill_text = "", ""
        for tag in sj.find_all(["h2", "h3", "div"]):
            t = tag.get_text(" ", strip=True)
            if t in ("Yêu cầu ứng viên", "Mô tả công việc", "Kỹ năng cần có"):
                parent_txt = tag.parent.get_text(" ", strip=True) if tag.parent else ""
                if t == "Kỹ năng cần có":
                    skill_text = parent_txt
                else:
                    jd_text += " " + parent_txt
        full_text = sj.get_text(" ", strip=True)
        jd_text = jd_text or full_text
        tech_stack = extract_skills_from_text_and_tags([skill_text], jd_text, cand["title"])
        if not tech_stack:
            return None
        m_exp = re.search(r"Kinh nghiệm\s*[:|]?\s*([^\n]{2,65}?)(?:Độ tuổi|Bằng cấp|Kỹ năng|Cấp bậc)", full_text)
        m_lvl = re.search(r"Cấp bậc\s*[:|]?\s*([^\n]{2,35}?)(?:Kinh nghiệm|Bằng cấp|Hình thức|Ngành nghề|Hạn nộp)", full_text)
        m_sz = re.search(r"Quy mô\s*[:|]?\s*([^\n]{2,40}?(?:nhân viên|người))", full_text, re.IGNORECASE)
        exp_years, exp_known = _extract_experience_info(m_exp.group(1) if m_exp else "", cand["title"], jd_text)
        location = parse_location(cand["loc_raw"])
        if location in ("Khác", "Chưa xác định"):
            if m_loc := re.search(r"(?:Địa điểm|Nơi làm việc)\s*[:|]?\s*([^\n·|]{2,45})", full_text):
                location = parse_location(m_loc.group(1))
        return _build_job_record(
            title=cand["title"], tech_stack=tech_stack, location=location, company_name=cand["company_name"],
            company_size=parse_company_size_tier(m_sz.group(1) if m_sz else None, cand["company_name"]),
            experience_years=exp_years, salary_min=cand["salary_min"], salary_max=cand["salary_max"],
            salary_mean=cand["salary_mean"], posted_date=parse_posted_date_topcv(cand["card_text"]),
            script_date=script_date_str, job_url=cand["job_url"], exp_years_known=exp_known,
            level_raw=m_lvl.group(1) if m_lvl else "",
        )

    return _resolve_jds_concurrently(candidates.values(), _fetch_jd, seen_urls, jobs, out_path, target_rows, workers)


def crawl_timviec365_it(seen_urls: set, jobs: List[Dict[str, Any]], out_path: str, target_rows: int, script_date_str: str, workers: int = 6) -> int:
    """Thu thập việc làm IT từ Timviec365."""
    if not HAS_HTTP_DEPS or len(seen_urls) >= target_rows:
        return 0

    logger.info("\n" + "=" * 60 + "\n🔍 NGUỒN WEB: [Timviec365 - IT Phần mềm]\n" + "=" * 60)
    templates = (
        "https://timviec365.vn/viec-lam-it-phan-mem-c13v0?page={page}",
        "https://timviec365.vn/viec-lam-it-phan-cung-mang-c26v0?page={page}",
    )
    candidates: Dict[str, Dict[str, Any]] = {}

    for tpl in templates:
        for page in range(1, 20):
            try:
                soup = _http_get_soup(tpl.format(page=page))
            except Exception:
                break
            cards = soup.select(".item_vl") if soup else []
            if not cards:
                break
            for card in cards:
                a = max(card.find_all("a", href=re.compile(r"-p\d+\.html$")), key=lambda el: len(el.get_text(" ", strip=True)), default=None)
                if not a:
                    continue
                title = a.get_text(" ", strip=True)
                href = a["href"].split("?")[0]
                href = ("https://timviec365.vn" + href) if href.startswith("/") else href
                if len(title) < 5 or not is_valid_it_job(title) or href in seen_urls or href in candidates:
                    continue
                txt = card.get_text(" | ", strip=True)
                parts = [p.strip() for p in txt.split("|") if p.strip()]
                sal_raw = next((p for p in parts if any(k in p.lower() for k in ("triệu", "tr", "vnđ", "usd", "$"))), "")
                s_min, s_max, s_mean = parse_salary_range(sal_raw)
                if s_mean is None:
                    continue
                comp_a = card.find("a", href=re.compile(r"-co\d+"))
                candidates[href] = {
                    "title": title,
                    "company_name": comp_a.get_text(" ", strip=True) if comp_a else "Chưa xác định",
                    "loc_raw": next((p for p in parts if len(p) <= 50 and parse_location(p) not in ("Khác", "Chưa xác định")), ""),
                    "card_text": txt, "salary_min": s_min, "salary_max": s_max, "salary_mean": s_mean, "job_url": href,
                }

    def _fetch_jd(cand: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        sj = _http_get_soup(cand["job_url"])
        if not sj:
            return None
        jd_parts = [
            box.get_text(" ", strip=True)
            for h in sj.find_all(["h2", "h3"])
            if any(k in h.get_text(" ", strip=True).lower() for k in ("mô tả", "yêu cầu"))
            and (box := (h.parent.parent if h.parent and h.parent.parent else h.parent))
        ]
        jd_text = " ".join(jd_parts) or sj.get_text(" ", strip=True)
        tech_stack = extract_skills_from_text_and_tags([], jd_text, cand["title"])
        if not tech_stack:
            return None
        full_text = sj.get_text(" ", strip=True)
        m_exp = re.search(r"Kinh nghiệm\s*[:|]?\s*([^\n]{2,35}?)(?:Hình thức|Cấp bậc|Số lượng|Hạn nộp|Yêu cầu)", full_text)
        m_lvl = re.search(r"Cấp bậc\s*[:|]?\s*([^\n]{2,35}?)(?:Kinh nghiệm|Hình thức|Số lượng|Ngành nghề)", full_text)
        m_sz = re.search(r"Quy mô\s*[:|]?\s*([^\n]{2,40}?(?:nhân viên|người))", full_text, re.IGNORECASE)
        exp_years, exp_known = _extract_experience_info(m_exp.group(1) if m_exp else "", cand["title"], jd_text)
        return _build_job_record(
            title=cand["title"], tech_stack=tech_stack, location=parse_location(cand["loc_raw"]),
            company_name=cand["company_name"], company_size=parse_company_size_tier(m_sz.group(1) if m_sz else None, cand["company_name"]),
            experience_years=exp_years, salary_min=cand["salary_min"], salary_max=cand["salary_max"],
            salary_mean=cand["salary_mean"], posted_date=parse_posted_date_topcv(cand["card_text"]),
            script_date=script_date_str, job_url=cand["job_url"], exp_years_known=exp_known,
            level_raw=m_lvl.group(1) if m_lvl else "",
        )

    return _resolve_jds_concurrently(candidates.values(), _fetch_jd, seen_urls, jobs, out_path, target_rows, workers)


def crawl_multi_source_jobs(
    target_rows: int = 1000,
    output_filename: str = "raw_jobs.csv",
    overwrite: bool = False,
    workers: int = 6,
) -> List[Dict[str, Any]]:
    """Thu thập dữ liệu tuyển dụng IT đa nguồn tới khi đủ target_rows."""
    os.makedirs(RAW_DATA_DIR, exist_ok=True)
    out_path = os.path.join(RAW_DATA_DIR, output_filename)
    if overwrite and os.path.exists(out_path):
        os.remove(out_path)
    seen_urls = load_seen_urls(out_path, output_filename, overwrite)
    script_date_str = datetime.now().strftime("%Y-%m-%d")
    jobs: List[Dict[str, Any]] = []

    logger.info(f"🚀 BẮT ĐẦU THU THẬP ĐA NGUỒN ({workers} Workers): Đang có {len(seen_urls)} dòng -> Mục tiêu: {target_rows} dòng chuẩn IT.")
    saved_html_dir = os.path.join(RAW_DATA_DIR, "html_pages")
    if os.path.isdir(saved_html_dir) and len(seen_urls) < target_rows:
        html_jobs = crawl_from_saved_html(saved_html_dir, target_rows=target_rows, output_filename=output_filename, overwrite=False)
        seen_urls.update(r["job_url"] for r in html_jobs)
        jobs.extend(html_jobs)

    for collector in (
        lambda: crawl_careerviet_it(seen_urls, jobs, out_path, target_rows, script_date_str, workers=workers),
        lambda: crawl_123job_it(seen_urls, jobs, out_path, target_rows, script_date_str, workers=workers),
        lambda: crawl_timviec365_it(seen_urls, jobs, out_path, target_rows, script_date_str, workers=workers),
        lambda: crawl_vietnamworks_api(seen_urls, jobs, out_path, target_rows, script_date_str),
        lambda: crawl_topdev_api(seen_urls, jobs, out_path, target_rows, script_date_str),
        lambda: crawl_glints_it(seen_urls, jobs, out_path, target_rows, script_date_str, workers=workers),
    ):
        if len(seen_urls) >= target_rows:
            break
        collector()

    if jobs:
        save_raw_data(jobs, filename=output_filename, overwrite=False)
    return jobs


# ==============================================================================
# ĐIỂM VÀO CLI
# ==============================================================================
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Thu thập dữ liệu tuyển dụng IT đa nguồn và chuẩn hóa Schema 13 cột.")
    parser.add_argument("--pages", type=int, default=50, help="Số trang tối đa cho mỗi chuyên mục (TopCV)")
    parser.add_argument("-n", "--target-total", type=int, default=1000, help="Mục tiêu tổng số dòng cần cào (mặc định: 1000)")
    parser.add_argument("--output", type=str, default="raw_jobs.csv", help="Tên file kết quả trong data/raw/")
    parser.add_argument("--overwrite", action="store_true", help="Xóa dữ liệu cũ và cào lại từ đầu")
    parser.add_argument("--workers", type=int, default=6, help="Số luồng song song đọc chi tiết JD (mặc định: 6)")
    parser.add_argument("--html-dir", type=str, default=None, help="Đọc ngoại tuyến các file .html TopCV đã lưu")
    parser.add_argument("--topcv-only", action="store_true", help="Chỉ chạy trình duyệt cào trực tiếp TopCV")
    args = parser.parse_args()

    mode_str = "GHI ĐÈ TỪ ĐẦU (--overwrite)" if args.overwrite else "CÀO NỐI TIẾP TÍCH LŨY (Mặc định)"
    print("=" * 75)
    print(f"📌 Chế độ: {mode_str} | Mục tiêu: {args.target_total} dòng | File: data/raw/{args.output}")
    print("=" * 75)

    if args.html_dir:
        jobs = crawl_from_saved_html(args.html_dir, target_rows=args.target_total, output_filename=args.output, overwrite=args.overwrite)
        if jobs:
            save_raw_data(jobs, filename=args.output, overwrite=False)
    elif args.topcv_only:
        jobs = crawl_topcv_automated(max_pages=args.pages, target_rows=args.target_total, output_filename=args.output, overwrite=args.overwrite, workers=args.workers)
        if jobs:
            save_raw_data(jobs, filename=args.output, overwrite=False)
    else:
        jobs = crawl_multi_source_jobs(target_rows=args.target_total, output_filename=args.output, overwrite=args.overwrite, workers=args.workers)

    print(f"\n✅ {'THÀNH CÔNG! Đã lưu dữ liệu vào data/raw/' + args.output if jobs else 'Quá trình hoàn tất.'}")
