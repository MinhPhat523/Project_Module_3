import re
import time
import os
from datetime import datetime, timedelta
import requests
from bs4 import BeautifulSoup
import pandas as pd

# Thư viện Selenium cho TopCV & VietnamWorks
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

# =====================================================================
# 1. CẤU HÌNH CHUNG & DANH SÁCH TỪ KHÓA CHUẨN HÓA 
# =====================================================================
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}

IT_POSITIVE_KEYWORDS = [
    "it", "phần mềm", "software", "lập trình", "developer", "dev",
    "data", "dữ liệu", "system", "hệ thống", "network", "mạng",
    "tester", "qa", "qc", "kiểm thử", "ai", "cloud", "devops", "security",
    "an ninh mạng", "bảo mật", "web", "mobile", "frontend", "backend", "fullstack",
    "java", "python", "php", ".net", "react", "node", "erp", "sap", "ba", "business analyst",
    "product owner", "scrum", "ui", "ux", "database", "sql", "helpdesk", "it support",
     "kỹ sư phần mềm", "kỹ sư cntt", "kỹ sư it", "kỹ sư hệ thống", "kỹ sư dữ liệu", 
     "kỹ sư mạng", "kỹ sư ai","tester",
]

EXCLUDED_KEYWORDS = [
    "kế toán", "accountant", "nhân sự", "hr ", "tuyển dụng",
    "kinh doanh", "sales", "marketing", "hành chính", "lễ tân", "xây dựng", "cơ khí", 
    "điện", "kiến trúc", "kết cấu", "môi trường", "hóa chất", "thực phẩm", "dệt may", "tư vấn", "đồ họa",
     "giảng viên", 
]

TECH_KEYWORDS = [
    "Python", "Java", "C#", "C++", "JavaScript", "TypeScript", "PHP", "Go", "Golang",
    "Ruby", "Swift", "Kotlin", "React", "ReactJS", "Angular", "Vue", "VueJS", "Node.js",
    "NodeJS", "Spring Boot", ".NET", "Laravel", "Django", "Flask", "SQL", "MySQL",
    "PostgreSQL", "MongoDB", "Redis", "AWS", "Azure", "GCP", "Docker", "Kubernetes",
    "K8s", "Linux", "Git", "CI/CD", "Jenkins", "Flutter", "React Native", "AI",
    "Machine Learning", "Deep Learning", "Data Engineer", "Power BI", "Tableau", "QA", "Tester"
]

# =====================================================================
# 2. CÁC HÀM XỬ LÝ & CHUẨN HÓA 13 CỘT DỮ LIỆU
# =====================================================================
def is_it_job(job_title: str) -> bool:
    title_lower = job_title.lower()
    if any(bad_word in title_lower for bad_word in EXCLUDED_KEYWORDS):
        return False
    return any(good_word in title_lower for good_word in IT_POSITIVE_KEYWORDS)

def parse_salary(salary_text: str):
    """Bóc tách lương về Triệu VNĐ, lọc trong khoảng [10, 200] triệu/tháng."""
    if not salary_text:
        return None, None, None

    text_lower = salary_text.lower().strip()
    if any(kw in text_lower for kw in ["cạnh tranh", "thỏa thuận", "thoả thuận", "thương lượng", "negotiable"]):
        return None, None, None

    # Loại bỏ dấu phẩy hàng nghìn (VD: 1,000 -> 1000)
    clean_text = text_lower.replace(",", "")
    numbers = re.findall(r"\d+(?:\.\d+)?", clean_text)
    if not numbers:
        return None, None, None

    nums = [float(n) for n in numbers]
    is_usd = ("usd" in text_lower) or ("$" in text_lower)

    if is_usd:
        nums = [round(n * 25.4 / 1000.0, 2) for n in nums]
    else:
        nums = [round(n / 1_000_000.0, 2) if n > 1000 else n for n in nums]

    if len(nums) >= 2:
        s_min, s_max = nums[0], nums[1]
        s_avg = round((s_min + s_max) / 2.0, 2)
    else:
        s_min = 0.0
        s_max = nums[0]
        s_avg = round(s_max / 2.0, 2)

    # Lọc điều kiện mức lương trung bình từ 10 - 200 triệu/tháng
    if not (10.0 <= s_avg <= 200.0):
        return None, None, None

    return s_min, s_max, s_avg


def extract_job_level(job_title: str) -> str:
    t = job_title.lower()
    if any(k in t for k in ["manager", "head", "director", "trưởng phòng"]):
        return "Manager"
    if any(k in t for k in ["lead", "leader", "trưởng nhóm", "principal", "architect"]):
        return "Lead"
    if "senior" in t or "sr." in t:
        return "Senior"
    if "middle" in t or "mid" in t:
        return "Middle"
    if "junior" in t or "jr." in t:
        return "Junior"
    if "fresher" in t or "mới ra trường" in t:
        return "Fresher"
    if "intern" in t or "thực tập" in t:
        return "Intern"
    return "Not Specified"

def normalize_job_role(title: str) -> str:
    if not title:
        return "Software Engineer"
    t = title.lower()

    # 1. Nhóm Data & AI
    if any(k in t for k in ["data scientist", "ai ", "artificial intelligence", "machine learning", 
                            "deep learning", "nlp", "computer vision", "trí tuệ nhân tạo"]):
        return "AI / ML Engineer"
    if any(k in t for k in ["data engineer", "data analyst", "dữ liệu", "bi ", "business intelligence", "etl", "big data"]):
        return "Data Engineer / Analyst"

    # 2. Nhóm Kiểm thử (QA/QC/Tester)
    if any(k in t for k in ["tester", "qa", "qc", "kiểm thử", "automation test", "manual test", "quality assurance"]):
        return "QA / Tester"

    # 3. Nhóm Quản lý & Phân tích nghiệp vụ (BA / PM / PO / Scrum)
    if any(k in t for k in ["business analyst", "phân tích nghiệp vụ", "ba ", "(ba)", "it ba"]):
        return "Business Analyst (BA)"
    if any(k in t for k in ["project manager", "product owner", "product manager", "scrum master", "quản trị dự án", "quản lý dự án", "pm "]):
        return "Project / Product Manager"

    # 4. Nhóm Thiết kế UI/UX
    if any(k in t for k in ["ui/ux", "ux/ui", "ui designer", "ux designer", "product designer", "thiết kế giao diện"]):
        return "UI/UX Designer"

    # 5. Nhóm Hạ tầng, Mạng, DevOps, Cloud, Bảo mật
    if any(k in t for k in ["devops", "devsecops", "sre", "cloud", "aws", "azure", "ci/cd"]):
        return "DevOps / Cloud Engineer"
    if any(k in t for k in ["security", "bảo mật", "an ninh mạng", "an toàn thông tin", "pentest", "soc "]):
        return "Cyber Security"
    if any(k in t for k in ["system admin", "sysadmin", "network", "quản trị mạng", "quản trị hệ thống", "hạ tầng", "infrastructure", "linux"]):
        return "System / Network Engineer"

    # 6. Nhóm Hỗ trợ kỹ thuật & ERP/SAP
    if any(k in t for k in ["erp", "sap", "odoo", "crm", "salesforce", "dynamics"]):
        return "ERP / CRM Consultant"
    if any(k in t for k in ["helpdesk", "it support", "hỗ trợ kỹ thuật", "it vận hành", "service desk", "kỹ thuật viên it"]):
        return "IT Support / Helpdesk"

    # 7. Nhóm Lập trình (Mobile / Frontend / Backend / Fullstack / Embedded / Game)
    if any(k in t for k in ["mobile", "android", "ios", "flutter", "react native", "swift", "kotlin"]):
        return "Mobile Developer"
    if any(k in t for k in ["fullstack", "full-stack", "full stack"]):
        return "Fullstack Developer"
    if any(k in t for k in ["frontend", "front-end", "front end", "reactjs", "react.js", "vue", "angular", "html/css"]):
        return "Frontend Developer"
    if any(k in t for k in ["backend", "back-end", "back end", "java", ".net", "dotnet", "c#", "nodejs", "node.js", "python", "php",
                             "golang", "ruby", "laravel", "spring"]):
        return "Backend Developer"
    if any(k in t for k in ["embedded", "nhúng", "iot", "firmware", "c/c++"]):
        return "Embedded / IoT Engineer"
    if any(k in t for k in ["game", "unity", "unreal"]):
        return "Game Developer"
    if any(k in t for k in ["brse", "cầu nối", "comtor"]):
        return "Bridge Engineer (BrSE)"

    # 8. Nhóm Lập trình viên / Kỹ sư phần mềm nói chung
    return "Software Engineer"  

def normalize_location(loc_text: str) -> str:
    t = loc_text.lower()
    if "hà nội" in t or "ha noi" in t:
        return "Ha Noi"
    if "hồ chí minh" in t or "ho chi minh" in t or "hcm" in t:
        return "Ho Chi Minh"
    if "đà nẵng" in t or "da nang" in t:
        return "Da Nang"
    if "remote" in t or "từ xa" in t:
        return "Remote"
    return "Other"

def normalize_company_size(size_text: str) -> str:
    if not size_text:
        return "Not Specified"

    # Tìm đúng cụm thông tin đi kèm từ khóa Quy mô / Company size / Nhân viên
    match = re.search(
        r"(?:quy mô\s*(?:công ty|doanh nghiệp)?|company\s*size|nhân sự)\s*:?\s*([^\n|•]{1,40})",
        size_text,
        re.I
    )
    # Nếu truyền vào cả trang dài có từ khóa thì chỉ lấy cụm số sau từ khóa;
    # nếu truyền sẵn chuỗi ngắn (VD: "1.000-4.999 nhân viên") thì giữ nguyên
    if match:
        target_text = match.group(1)
    elif len(size_text.strip()) <= 40:
        target_text = size_text
    else:
        return "Not Specified"

    nums = re.findall(r"\d+", target_text.replace(",", "").replace(".", ""))
    if not nums:
        return "Not Specified"

    max_emp = max(int(n) for n in nums)
    if max_emp > 1000:
        return "Very Large"
    elif max_emp >= 500:
        return "Large"
    elif max_emp >= 200:
        return "Medium"
    return "Small"

def parse_experience_years(exp_raw: str) -> float:
    if not exp_raw:
        return 0.0
    t = exp_raw.lower()
    if "không yêu cầu" in t or "not require" in t or "chưa có" in t:
        return 0.0

    nums = re.findall(r"\d+(?:\.\d+)?", t)
    if not nums:
        return 0.0

    # Tính giá trị trung bình nếu có khoảng (VD: 1-2 hoặc 3-6), ngược lại lấy số đầu tiên
    if len(nums) >= 2:
        val = (float(nums[0]) + float(nums[1])) / 2.0
    else:
        val = float(nums[0])

    # Nếu đơn vị là tháng (VD: "6 tháng", "3-6 tháng") -> chia cho 12 để quy đổi ra năm
    if "tháng" in t or "month" in t:
        return round(val / 12.0, 2)

    # Xử lý trường hợp ghi "dưới 1 năm" -> lấy khoảng 0.5 năm
    if "dưới 1" in t or "under 1" in t:
        return 0.5

    return round(val, 2)

def parse_posted_date(text: str) -> str:
    today = datetime.now()
    if not text:
        return today.strftime("%Y-%m-%d")

    t = text.lower()

    # 1. Ưu tiên bắt ngày cụ thể dd/mm/yyyy (VD: "Ngày đăng 21/11/2026" ở Vieclam24h hoặc "Cập nhật 28/07/2025" ở Timviec365)
    exact_match = re.search(r"(?:ngày đăng|cập nhật)\s*:?\s*(\d{1,2})[-/](\d{1,2})[-/](\d{4})", t)
    if exact_match:
        d, m, y = map(int, exact_match.groups())
        try:
            return datetime(y, m, d).strftime("%Y-%m-%d")
        except ValueError:
            pass

    # 2. Xử lý mốc tương đối: "Đăng x giờ/phút/giây trước" hoặc "Hôm nay"
    if any(k in t for k in ["giờ trước", "phút trước", "giây trước", "hôm nay", "vừa xong", "mới đăng"]):
        return today.strftime("%Y-%m-%d")
    if "hôm qua" in t:
        return (today - timedelta(days=1)).strftime("%Y-%m-%d")

    # 3. Xử lý: Đăng x năm trước (lấy năm trừ x, giữ nguyên ngày tháng; tránh lỗi ngày 29/02 năm nhuận)
    year_match = re.search(r"(?:đăng(?:\s*lại)?|cập nhật)?\s*:?\s*(\d+)\s*năm\s*trước", t)
    if year_match:
        x = int(year_match.group(1))
        new_year = today.year - x
        try:
            return today.replace(year=new_year).strftime("%Y-%m-%d")
        except ValueError:
            # Nếu hôm nay là 29/02 mà năm trừ đi không nhuận thì lùi về 28/02
            return today.replace(year=new_year, day=28).strftime("%Y-%m-%d")

    # 4. Xử lý: Đăng x tháng trước (lấy hôm nay trừ x * 30 ngày -> tự động lùi tháng/năm, không bao giờ âm)
    month_match = re.search(r"(?:đăng(?:\s*lại)?|cập nhật)?\s*:?\s*(\d+)\s*tháng\s*trước", t)
    if month_match:
        x = int(month_match.group(1))
        return (today - timedelta(days=x * 30)).strftime("%Y-%m-%d")

    # 5. Xử lý: Đăng x tuần trước (lấy hôm nay trừ x * 7 ngày)
    week_match = re.search(r"(?:đăng(?:\s*lại)?|cập nhật)?\s*:?\s*(\d+)\s*tuần\s*trước", t)
    if week_match:
        x = int(week_match.group(1))
        return (today - timedelta(days=x * 7)).strftime("%Y-%m-%d")

    # 6. Xử lý: Đăng x ngày trước (lấy hôm nay trừ x ngày)
    day_match = re.search(r"(?:đăng(?:\s*lại)?|cập nhật)?\s*:?\s*(\d+)\s*ngày\s*trước", t)
    if day_match:
        x = int(day_match.group(1))
        return (today - timedelta(days=x)).strftime("%Y-%m-%d")

    return today.strftime("%Y-%m-%d")


def extract_tech_stack(text: str) -> str:

    if not text:
        return "General IT"
    found = []
    text_lower = text.lower()
    for tech in TECH_KEYWORDS:
        # Dùng regex word boundary để tránh bắt nhầm chữ 'Go' trong 'Good'
        pattern = r'(?<![a-zA-Z0-9])' + re.escape(tech.lower()) + r'(?![a-zA-Z0-9])'
        if re.search(pattern, text_lower):
            found.append(tech)
    return ";".join(found) if found else "General IT"

def init_selenium_driver():
    chrome_options = Options()
    chrome_options.add_argument("--headless=new")  # Chạy ẩn trình duyệt (bỏ dòng này nếu muốn xem trực tiếp)
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument(f"user-agent={HEADERS['User-Agent']}")
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=chrome_options)
    return driver

# =====================================================================
# 3. MODULE CÀO DỮ LIỆU CAREERVIET
# =====================================================================
def crawl_careerviet(max_pages: int = 8):
    print("\n--- [1/6] BẮT ĐẦU CÀO CAREERVIET ---")
    jobs_data = []
    today_str = datetime.now().strftime("%Y-%m-%d")

    for page in range(1, max_pages + 1):
        # URL danh mục CNTT - Phần mềm trên CareerViet
        if page == 1:
            url = "https://careerviet.vn/viec-lam/cntt-phan-mem-c1-vi.html"
        else:
            url = f"https://careerviet.vn/viec-lam/cntt-phan-mem-c1-trang-{page}-vi.html"

        try:
            res = requests.get(url, headers=HEADERS, timeout=15)
            if res.status_code != 200:
                continue
            soup = BeautifulSoup(res.text, "html.parser")
            job_cards = soup.find_all("div", class_="job-item")
            if not job_cards:
                break

            for card in job_cards:
                title_tag = card.find("a", class_="job_link")
                if not title_tag:
                    continue
                job_title = title_tag.get_text(strip=True)
                job_url = title_tag.get("href", "").strip()
                if job_url.startswith("/"):
                    job_url = "https://careerviet.vn" + job_url
                if not is_it_job(job_title):
                    continue

                salary_tag = card.find("div", class_="salary")
                salary_raw = salary_tag.get_text(strip=True) if salary_tag else ""
                s_min, s_max, s_avg = parse_salary(salary_raw)
                if s_avg is None:
                    continue

                comp_tag = card.find("a", class_="company-name")
                company_name = comp_tag.get_text(strip=True) if comp_tag else "Unknown"

                loc_tag = card.find("div", class_="location")
                location = normalize_location(loc_tag.get_text(strip=True) if loc_tag else "")

                time_tag = card.find("div", class_="time")
                time_raw = time_tag.get_text(" ", strip=True) if time_tag else ""
                date_match = re.search(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", time_raw)
                if date_match:
                    d, m, y = date_match.groups()
                    posted_date = f"{y}-{int(m):02d}-{int(d):02d}"
                else:
                    posted_date = today_str

                # Truy cập trang chi tiết để lấy quy mô công ty, kinh nghiệm và mô tả tech_stack
                exp_raw = "1 - 2 năm"
                size_raw = ""
                full_desc = job_title
                try:
                    detail_res = requests.get(job_url, headers=HEADERS, timeout=10)
                    if detail_res.status_code == 200:
                        d_soup = BeautifulSoup(detail_res.text, "html.parser")
                        page_text = d_soup.get_text(" ", strip=True)
                        full_desc += " " + page_text

                        # 1. Lấy kinh nghiệm trong thẻ li
                        for li in d_soup.find_all("li"):
                            txt = li.get_text(" ", strip=True)
                            if txt.startswith("Kinh nghiệm") and len(txt) < 40:
                                exp_raw = txt.replace("Kinh nghiệm", "").lstrip(": ").strip()
                                break

                        if exp_raw == "1 - 2 năm":
                            exp_m = re.search(r"Kinh nghiệm\s*:?\s*(Không yêu cầu[^\n|•]*|\d+[^\n|•]{0,15}(?:năm|tháng))", page_text, re.I)
                            if exp_m:
                                exp_raw = exp_m.group(1).strip()


                        # 2. Lấy quy mô công ty trực tiếp từ văn bản toàn trang (bắt dạng 1.000-4.999, 25-99, Trên 500...)
                        size_match = re.search(
                            r"Quy mô(?:\s+công ty)?\s*:?\s*([\d\.,]+\s*[-–]\s*[\d\.,]+|(?:Trên|Dưới|Hơn|<|>)\s*[\d\.,]+|[\d\.,]+\s*(?:nhân viên)?)",
                            page_text,
                            re.I
                        )
                        if size_match:
                            size_raw = size_match.group(1)

                        upd_match = re.search(r"Ngày cập nhật\s*:?\s*(\d{1,2})[-/](\d{1,2})[-/](\d{4})", page_text, re.I)
                        if upd_match:
                            d, m, y = upd_match.groups()
                            posted_date = f"{y}-{int(m):02d}-{int(d):02d}"
                except Exception:
                    pass

                jobs_data.append({
                    "job_title": job_title,
                    "job_level": extract_job_level(job_title),
                    "company_name": company_name,
                    "company_size": normalize_company_size(size_raw),
                    "location": location,
                    "experience_raw": exp_raw,
                    "experience_years": parse_experience_years(exp_raw),
                    "tech_stack": extract_tech_stack(full_desc),
                    "salary_min": s_min,
                    "salary_max": s_max,
                    "salary_avg": s_avg,
                    "job_url": job_url,
                    "posted_date": posted_date,
                    "script_date": today_str
                })
                time.sleep(0.5)
            time.sleep(1.5)

        except Exception as e:
            print(f"[ERROR CareerViet] Trang {page}: {e}")

    print(f"-> Hoàn thành CareerViet: {len(jobs_data)} tin hợp lệ.")
    return jobs_data


# =====================================================================
# 4. MODULE CÀO DỮ LIỆU TOPCV
# =====================================================================
def crawl_topcv(driver, max_pages: int = 3):
    print("\n--- [2/6] BẮT ĐẦU CÀO TOPCV ---")
    jobs_data = []
    seen_urls = set()
    today_str = datetime.now().strftime("%Y-%m-%d")

    base_salary_urls = [
        "https://www.topcv.vn/tim-viec-lam-it?salary=5&salary_min=10000000&salary_max=15000000&type_keyword=1&disable_auto_detect_type_keyword=1",
        "https://www.topcv.vn/tim-viec-lam-it?salary=7&salary_min=15000000&salary_max=20000000&type_keyword=1&disable_auto_detect_type_keyword=1",
        "https://www.topcv.vn/tim-viec-lam-it?salary=8&salary_min=20000000&salary_max=25000000&type_keyword=1&disable_auto_detect_type_keyword=1",
        "https://www.topcv.vn/tim-viec-lam-it?salary=9&salary_min=25000000&salary_max=30000000&type_keyword=1&disable_auto_detect_type_keyword=1",
        "https://www.topcv.vn/tim-viec-lam-it?salary=10&salary_min=30000000&salary_max=50000000&type_keyword=1&disable_auto_detect_type_keyword=1",
        "https://www.topcv.vn/tim-viec-lam-it?salary=11&salary_min=50000000&type_keyword=1&disable_auto_detect_type_keyword=1"
    ]

    raw_items = []

    # GIAI ĐOẠN 1: Chỉ quét trang danh sách để gom đủ ~320 tin (y hệt bản gốc chạy cực nhanh, không dính Captcha)
    for base_url in base_salary_urls:
        for page in range(1, max_pages + 1):
            local_driver = init_selenium_driver()
            try:
                if page == 1:
                    url = f"{base_url}&sba=1&saturday_status=0"
                else:
                    url = f"{base_url}&page={page}&saturday_status=0&sba=1"

                print(f"[TopCV] Đang tải trang {page}: {url}")
                local_driver.get(url)
                time.sleep(6)

                soup = BeautifulSoup(local_driver.page_source, "html.parser")
                job_cards = soup.find_all("div", class_="job-item-search-result")
                if not job_cards:
                    print(f"  -> Trang {page}: Hết tin (hoặc gặp Captcha), chuyển sang mốc lương tiếp theo.")
                    break

                print(f"  -> Trang {page}: Quét được {len(job_cards)} thẻ việc làm.")
                for card in job_cards:
                    title_tag = card.select_one("h3.title a, .title a")
                    if not title_tag:
                        continue
                    job_title = title_tag.get_text(" ", strip=True)
                    job_url = title_tag.get("href", "").split("?")[0]

                    if not job_url or job_url in seen_urls or not is_it_job(job_title):
                        continue

                    salary_tag = card.select_one("label.title-salary, .title-salary")
                    salary_raw = salary_tag.get_text(strip=True) if salary_tag else ""
                    s_min, s_max, s_avg = parse_salary(salary_raw)
                    if s_avg is None:
                        continue

                    seen_urls.add(job_url)

                    comp_tag = card.select_one("a.company, .company-name, a[href*='/cong-ty/']")
                    company_name = comp_tag.get_text(" ", strip=True) if comp_tag else "Unknown"

                    loc_tag = card.select_one("label.address, .address")
                    location = normalize_location(loc_tag.get_text(strip=True) if loc_tag else "")

                    card_text = card.get_text(" ", strip=True)
                    posted_date = parse_posted_date(card_text)

                    exp_match = re.search(r"(\d+\s*[-–]\s*\d+\s*năm|\d+\s*năm|không yêu cầu|dưới 1 năm)", card_text, re.I)
                    exp_raw = exp_match.group(1) if exp_match else "1 năm"

                    raw_items.append({
                        "job_title": job_title,
                        "company_name": company_name,
                        "location": location,
                        "card_text": card_text,
                        "posted_date": posted_date,
                        "exp_raw": exp_raw,
                        "s_min": s_min,
                        "s_max": s_max,
                        "s_avg": s_avg,
                        "job_url": job_url,
                    })
            except Exception as e:
                print(f"[ERROR TopCV] Trang {page}: {e}")
            finally:
                local_driver.quit()
                time.sleep(2)

    print(f"[TopCV] Đã gom được {len(raw_items)} link hợp lệ. Bắt đầu lấy Quy mô công ty...")

    # GIAI ĐOẠN 2: Vào từng link chi tiết để lấy Quy mô công ty (tự khởi tạo lại driver mỗi 25 link để né chặn)
    detail_driver = init_selenium_driver()
    try:
        for idx, item in enumerate(raw_items):
            if idx > 0 and idx % 25 == 0:
                detail_driver.quit()
                time.sleep(3)
                detail_driver = init_selenium_driver()

            size_raw = ""
            detail_text = item["card_text"]
            exp_raw = item["exp_raw"]
            try:
                detail_driver.get(item["job_url"])
                time.sleep(2.5)
                d_soup = BeautifulSoup(detail_driver.page_source, "html.parser")
                detail_text = d_soup.get_text(" ", strip=True)

                size_match = re.search(
                    r"Quy mô\s*:?\s*(\d[\d\.,]*\s*[-–~]\s*\d[\d\.,]*\s*nhân viên|(?:Trên|Dưới)\s*\d[\d\.,]*\s*nhân viên|\d[\d\.,]*\s*\+?\s*nhân viên)",
                    detail_text,
                    re.I
                )
                if size_match:
                    size_raw = size_match.group(1)

                exp_m_inner = re.search(
                    r"Kinh nghiệm\s*:?\s*(Không yêu cầu|Chưa có kinh nghiệm|Dưới 1 năm|\d+\s*[-–]\s*\d+\s*năm|\d+\+?\s*năm)",
                    detail_text,
                    re.I
                )
                if exp_m_inner:
                    exp_raw = exp_m_inner.group(1)
            except Exception:
                pass

            jobs_data.append({
                "job_title": item["job_title"],
                "job_level": extract_job_level(item["job_title"]),
                "company_name": item["company_name"],
                "company_size": normalize_company_size(size_raw),
                "location": item["location"],
                "experience_raw": exp_raw,
                "experience_years": parse_experience_years(exp_raw),
                "tech_stack": extract_tech_stack(detail_text),
                "salary_min": item["s_min"],
                "salary_max": item["s_max"],
                "salary_avg": item["s_avg"],
                "job_url": item["job_url"],
                "posted_date": item["posted_date"],
                "script_date": today_str,
            })
    finally:
        detail_driver.quit()

    return jobs_data


# =====================================================================
# 5. MODULE CÀO DỮ LIỆU VIETNAMWORKS
# =====================================================================
def crawl_vietnamworks(driver, max_pages=14):
    print("\n--- [3/6] BẮT ĐẦU CÀO VIETNAMWORKS ---")
    jobs_data = []
    seen_urls = set()
    today_str = datetime.now().strftime("%Y-%m-%d")

    # Danh sách các nguồn trên VietnamWorks: Danh mục CNTT (g=5) + Các từ khóa chuyên ngành IT
    search_sources = [
        ("Danh mục CNTT", "https://www.vietnamworks.com/viec-lam?g=5", 13),
        ("Từ khóa Developer", "https://www.vietnamworks.com/viec-lam?q=developer", 6),
        ("Từ khóa Software", "https://www.vietnamworks.com/viec-lam?q=software", 6),
        ("Từ khóa Data", "https://www.vietnamworks.com/viec-lam?q=data", 5),
        ("Từ khóa Tester/QA", "https://www.vietnamworks.com/viec-lam?q=tester,qa", 4),
        ("Từ khóa System/Network", "https://www.vietnamworks.com/viec-lam?q=system,network", 4),
    ]
    for source_name, base_url, pages in search_sources:
            print(f"Đang quét nguồn VietnamWorks: {source_name}")
            for page in range(1, pages + 1):
                url = base_url if page == 1 else f"{base_url}&page={page}"
                print(f"  [Trang {page}/{pages}]: {url}")
                before_count = len(jobs_data)

            try:
                driver.get(url)
                time.sleep(3)

                last_height = 0
                while True:
                    current_pos += 800
                    driver.execute_script(f"window.scrollTo(0, {current_pos});")
                    time.sleep(0.4)
                    if current_pos >= driver.execute_script("return document.body.scrollHeight"):
                        break

                soup = BeautifulSoup(driver.page_source, "html.parser")
                job_links = soup.find_all("a", href=re.compile(r"-jv/|-viec-lam/.*-\d+-jv"))

                for a_tag in job_links:
                    job_title = re.sub(r"^Mới\s*", "", a_tag.get_text(strip=True)).strip()
                    if len(job_title) < 5:
                        continue

                    job_url = a_tag.get("href", "").split("?")[0]
                    if job_url.startswith("/"):
                        job_url = "https://vietnamworks.com" + job_url

                    if job_url in seen_urls or not is_it_job(job_title):
                        continue
                    seen_urls.add(job_url)

                    # Lấy thẻ bao ngoài ở danh sách để tìm tên công ty và location dự phòng
                    card = a_tag
                    for _ in range(4):
                        if card.parent:
                            card = card.parent
                    card_text = card.get_text(" | ", strip=True)

                    # Chặn sớm nếu thẻ ngoài danh sách ghi thẳng "Thương lượng"
                    if re.search(r"\bthương lượng\b|\bnegotiable\b", card_text, re.I):
                        continue

                    comp_tag = card.find("a", href=re.compile(r"/nha-tuyen-dung/|/cong-ty/"))
                    company_name = comp_tag.get_text(strip=True) if comp_tag else "Unknown"

                    posted_date = parse_posted_date(card_text)
                    detail_text = card_text
                    size_raw = ""
                    salary_raw = ""

                    # Mở trang chi tiết để lấy chính xác Mức lương, Quy mô công ty & Ngày đăng
                    try:
                        driver.get(job_url)
                        time.sleep(2.5)
                        d_soup = BeautifulSoup(driver.page_source, "html.parser")
                        detail_text = d_soup.get_text(" ", strip=True)

                        # Lấy vùng thông tin ngay dưới tiêu đề H1 (nơi chứa mức lương như "$ 1,000-2,000 /tháng", "16tr-20tr đ/tháng", hoặc "Thương lượng")
                        h1_tag = d_soup.find("h1")
                        header_text = ""
                        if h1_tag and h1_tag.parent:
                            header_text = h1_tag.parent.get_text(" | ", strip=True)

                        # Kiểm tra xem có phải "Thương lượng" không
                        if re.search(r"\bthương lượng\b|\bnegotiable\b", header_text, re.I):
                            continue

                        # Bắt chuỗi lương hỗ trợ cả: "$ 1,000-2,000", "16tr-20tr", "20 - 35 triệu", "Tới $3,000", "Từ 15tr"
                        sal_match = re.search(
                            r"(\$\s*\d[\d,\.]*\s*(?:[-–~]\s*\$?\s*\d[\d,\.]*)?|"
                            r"\d[\d,\.]*\s*(?:[-–~]\s*\d[\d,\.]*)?\s*(?:usd|triệu|tr\b|m\b)|"
                            r"(?:tới|từ|lên đến|up to)\s*(?:\$\s*)?\d[\d,\.]*\s*(?:usd|triệu|tr\b|m\b)?)",
                            header_text if header_text else detail_text[:1000],
                            re.I
                        )
                        if sal_match:
                            salary_raw = sal_match.group(0)

                        # Bắt quy mô công ty ở khung bên phải
                        size_match = re.search(
                            r"(\d[\d\.,]*\s*[-–~]\s*\d[\d\.,]*\s*nhân viên|(?:Trên|Dưới|Hơn)\s*\d[\d\.,]*\s*nhân viên|\d[\d\.,]*\s*\+?\s*nhân viên)",
                            detail_text,
                            re.I
                        )
                        if size_match:
                            size_raw = size_match.group(1)

                        # Cập nhật ngày đăng chính xác
                        posted_date = parse_posted_date(detail_text)
                    except Exception:
                        pass

                    # Chuyển đổi và kiểm tra điều kiện lương [10, 200] triệu
                    s_min, s_max, s_avg = parse_salary(salary_raw)
                    if s_avg is None:
                        continue

                    jobs_data.append({
                        "job_title": job_title,
                        "job_level": extract_job_level(job_title),
                        "company_name": company_name,
                        "company_size": normalize_company_size(size_raw),
                        "location": normalize_location(card_text),
                        "experience_raw": "2 năm",
                        "experience_years": 2.0,
                        "tech_stack": extract_tech_stack(detail_text),
                        "salary_min": s_min,
                        "salary_max": s_max,
                        "salary_avg": s_avg,
                        "job_url": job_url,
                        "posted_date": posted_date,
                        "script_date": today_str,
                    })

                added_count = len(jobs_data) - before_count
                print(f"  -> Trang {page}: Tìm thấy {len(job_links)} thẻ link | Lưu thêm {added_count} tin hợp lệ (Tổng: {len(jobs_data)})")

                if len(job_links) < 20:
                    break

            except Exception as e:
                print(f"[ERROR VietnamWorks] Trang {page}: {e}")

    print(f"--> Hoàn thành VietnamWorks: Lấy được {len(jobs_data)} tin hợp lệ.")
    return jobs_data

# =====================================================================
# 7. MODULE CÀO DỮ LIỆU VIỆC LÀM 24H (VIECLAM24H.VN)
# =====================================================================
def crawl_vieclam24h(driver, max_pages: int = 10):
    print("\n--- [4/6] BẮT ĐẦU CÀO VIỆC LÀM 24H ---")
    jobs_data = []
    seen_urls = set()
    today_str = datetime.now().strftime("%Y-%m-%d")

    for page in range(1, max_pages + 1):
        if page == 1:
            url = "https://vieclam24h.vn/viec-lam-it-phan-mem-o8.html"
        else:
            url = f"https://vieclam24h.vn/viec-lam-it-phan-mem-o8.html?page={page}"
        print(f"[Vieclam24h] Đang tải trang {page}: {url}") 
        before_count = len(jobs_data)
        try:
            driver.get(url)
            time.sleep(4)

            soup = BeautifulSoup(driver.page_source, "html.parser")
            # Tìm tất cả link chi tiết việc làm (đuôi .html có chứa id...)
            a_tags = soup.find_all("a", href=re.compile(r"id\d+\.html"))
            if not a_tags:
                print(f"[Vieclam24h] Hết tin tại trang {page}.")
                break

            page_items = []
            for a_tag in a_tags:
                title = a_tag.get_text(strip=True)
                href = a_tag.get("href", "")
                if not title or len(title) < 4:
                    continue

                # Loại bỏ phần tham số ?open_from=... sau dấu ? để link sạch và không bị trùng
                clean_href = href.split("?")[0]
                if clean_href.startswith("/"):
                    clean_href = "https://vieclam24h.vn" + clean_href

                if clean_href in seen_urls:
                    continue

                # Leo lên thẻ cha bao quanh tin tuyển dụng ở danh sách ngoài (Hình 1)
                card = a_tag
                for _ in range(9):
                    if card.parent:
                        card = card.parent
                        txt = card.get_text(" ", strip=True)
                        if any(k in txt.lower() for k in ["triệu", "usd", "thỏa thuận", "cạnh tranh"]):
                            break

                card_text = card.get_text("\n", strip=True) if card else title
                page_items.append((title, clean_href, card_text))
                seen_urls.add(clean_href)

            for job_title, job_url, card_text in page_items:
                # 1. Kiểm tra mức lương ngay từ danh sách ngoài (VD: "12 - 15 triệu", "11 - 22 triệu")
                salary_match = re.search(
                    r"(\$?\d[\d,\.]*\s*[-–]\s*\$?\d[\d,\.]*\s*(?:USD|triệu|tr|\$)|(?:Lên đến|Trên|Dưới|Tới|Từ|Đến|Up to|From)\s*\$?\d[\d,\.]*\s*(?:USD|triệu|tr|\$))",
                    card_text,
                    re.I
                )
                salary_raw = salary_match.group(0) if salary_match else ""
                s_min, s_max, s_avg = parse_salary(salary_raw)
                if s_avg is None:
                    continue  # Bỏ qua tin "Thỏa thuận" hoặc ngoài khoảng 10 - 200 triệu

                # Tách tên công ty và địa điểm từ thẻ ngoài (Hình 1)
                lines = [l.strip() for l in card_text.split("\n") if l.strip()]
                addr_label = d_soup.find(string=re.compile(r"Địa chỉ\s*:", re.I))
                if addr_label:
                    curr = addr_label.parent
                    for _ in range(6):
                        if not curr:
                            break
                        lines = [line.strip() for line in curr.get_text("\n").split("\n") if line.strip()]
                        for idx, line in enumerate(lines):
                            if "địa chỉ" in line.lower() and idx > 0:
                                cand = lines[idx - 1]
                                if len(cand) > 3 and not any(k in cand.lower() for k in ["thông tin", "xem trang", "theo dõi"]):
                                    company_name = cand
                                    break
                        if company_name != "Unknown":
                            break
                        curr = curr.parent
                location = normalize_location(card_text)
                exp_raw = "1 năm"
                exp_m_outer = re.search(r"(\d+\s*[-–]\s*\d+\s*năm|\d+\s*năm|không yêu cầu|dưới 1 năm)", card_text, re.I)
                if exp_m_outer:
                    exp_raw = exp_m_outer.group(1)

                # 2. Truy cập trang chi tiết (Hình 3) để lấy Quy mô công ty & Tech stack
                size_raw = ""
                detail_text = card_text
                try:
                    driver.get(job_url)
                    time.sleep(2)
                    d_soup = BeautifulSoup(driver.page_source, "html.parser")
                    detail_text = d_soup.get_text(" ", strip=True)

                    # Bắt chính xác tên công ty ở trang chi tiết Việc Làm 24h (tránh dính "Việc làm tương tự cho bạn")
                    for a_tag in d_soup.select("a[href*='/nha-tuyen-dung/'], a[href*='/danh-sach-cong-ty/']"):
                        txt = a_tag.get_text(" ", strip=True)
                        if len(txt) > 4 and "xem trang công ty" not in txt.lower():
                            company_name = txt
                            break

                    if company_name == "Unknown":
                        btn = d_soup.find(string=re.compile(r"Xem trang công ty", re.I))
                        if btn:
                            curr = btn.parent
                            for _ in range(4):
                                if not curr:
                                    break
                                lines = [l.strip() for l in curr.get_text("\n").split("\n") if l.strip()]
                                for line_idx, line in enumerate(lines):
                                    if line.lower().startswith("địa chỉ") and line_idx > 0:
                                        cand = lines[line_idx - 1]
                                        if len(cand) > 4 and not re.search(r"việc làm tương tự|triệu|thỏa thuận", cand, re.I):
                                            company_name = cand
                                            break
                                if company_name != "Unknown":
                                    break
                                curr = curr.parent


                    # Bắt Quy mô công ty ở khung bên phải (Hình 3: "Quy mô: 10 - 150 nhân viên")
                    size_match = re.search(
                        r"Quy mô\s*:?\s*(\d[\d,\.]*\s*[-–]\s*\d[\d,\.]*\s*nhân viên|(?:Trên|Dưới)\s*\d[\d,\.]*\s*nhân viên)",
                        detail_text,
                        re.I
                    )
                    if size_match:
                        size_raw = size_match.group(1)

                    # Cập nhật lại Kinh nghiệm nếu trang chi tiết ghi rõ hơn
                    exp_m_inner = re.search(
                        r"Kinh nghiệm\s*:?\s*(Không yêu cầu|Dưới 1 năm|\d+\s*[-–]\s*\d+\s*năm|\d+\+?\s*năm)",
                        detail_text,
                        re.I
                    )
                    if exp_m_inner:
                        exp_raw = exp_m_inner.group(1)

                    posted_date = parse_posted_date(detail_text)

                except Exception:
                    pass

                jobs_data.append({
                    "job_title": job_title,
                    "job_level": extract_job_level(job_title),
                    "company_name": company_name,
                    "company_size": normalize_company_size(size_raw),
                    "location": location,
                    "experience_raw": exp_raw,
                    "experience_years": parse_experience_years(exp_raw),
                    "tech_stack": extract_tech_stack(detail_text),
                    "salary_min": s_min,
                    "salary_max": s_max,
                    "salary_avg": s_avg,
                    "job_url": job_url,
                    "posted_date": posted_date,
                    "script_date": today_str,
                })
            added_count = len(jobs_data) - before_count
            print(f"   => [Tiến trình] Trang {page}: +{added_count} tin hợp lệ | Tổng cộng: {len(jobs_data)} tin")
        except Exception as e:
            print(f"[ERROR Vieclam24h] Trang {page}: {e}")

    print(f"-> Hoàn thành Việc Làm 24h: {len(jobs_data)} tin hợp lệ.")
    return jobs_data

# =====================================================================
# 5D. MODULE CÀO DỮ LIỆU TÌM VIỆC 365 (IT PHẦN MỀM & IT PHẦN CỨNG)
# =====================================================================
def crawl_timviec365(driver, max_pages: int = 8):
    print("\n--- [5/6] BẮT ĐẦU CÀO TÌM VIỆC 365 ---")
    jobs_data = []
    seen_urls = set()
    today_str = datetime.now().strftime("%Y-%m-%d")

    # 2 đường link danh mục IT phần mềm & IT phần cứng - mạng trên Timviec365
    categories_url = [
        "https://timviec365.vn/viec-lam-it-phan-mem-c13v0",
        "https://timviec365.vn/viec-lam-it-phan-cung-mang-c26v0",
    ]

    for base_url in categories_url:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}?page={page}"
            print(f"[Timviec365] Đang tải trang {page}: {url}")
            before_count = len(jobs_data)

            try:
                driver.get(url)
                time.sleep(4)

                soup = BeautifulSoup(driver.page_source, "html.parser")
                # Tìm tất cả link chi tiết việc làm trên Timviec365 (dạng ...-p123456.html)
                a_tags = soup.find_all("a", href=re.compile(r"-p\d+\.html$"))
                if not a_tags:
                    print(f"[Timviec365] Hết tin tại trang {page}.")
                    break

                page_items = []
                for a_tag in a_tags:
                    title = a_tag.get("title") or a_tag.get_text(strip=True)
                    href = a_tag.get("href", "")
                    if not title or len(title) < 4:
                        continue

                    clean_href = href.split("?")[0]
                    if clean_href.startswith("/"):
                        clean_href = "https://timviec365.vn" + clean_href

                    if clean_href in seen_urls:
                        continue

                    # Leo lên thẻ cha bao quanh card tin tuyển dụng để lấy lương & địa điểm
                    card = a_tag
                    for _ in range(5):
                        if card.parent:
                            card = card.parent
                            txt = card.get_text(" ", strip=True)
                            if any(k in txt.lower() for k in ["triệu", "usd", "thỏa thuận", "cạnh tranh", "vnđ"]):
                                break

                    card_text = card.get_text("\n", strip=True) if card else title
                    page_items.append((title, clean_href, card_text))
                    seen_urls.add(clean_href)

                for job_title, job_url, card_text in page_items:
                    # 1. Kiểm tra mức lương (VD: "15 - 20 triệu", "1000 - 2000 USD", "Lên đến 30 triệu")
                    salary_match = re.search(
                        r"(\$?\d[\d,\.]*\s*[-–]\s*\$?\d[\d,\.]*\s*(?:USD|VNĐ|VND|triệu|tr|\$)|"
                        r"(?:Lên đến|Trên|Dưới|Tới|Từ|Đến|Up to|From)?\s*\$?\d[\d,\.]+\s*(?:USD|VNĐ|VND|triệu|tr|\$))",
                        card_text,
                        re.I
                    )
                    salary_raw = salary_match.group(0) if salary_match else ""
                    s_min, s_max, s_avg = parse_salary(salary_raw)
                    if s_avg is None:
                        continue  # Bỏ qua tin "Thỏa thuận" hoặc ngoài khoảng 10 - 200 triệu

                    # Tách tên công ty và địa điểm từ danh sách ngoài
                    lines = [l.strip() for l in card_text.split("\n") if l.strip()]
                    company_name = "Unknown"
                    for idx, line in enumerate(lines):
                        if job_title in line and idx + 1 < len(lines):
                            company_name = lines[idx + 1]
                            break

                    location = normalize_location(card_text)
                    exp_raw = "1 năm"
                    size_raw = ""
                    posted_date = today_str
                    detail_text = card_text

                    # 2. Mở trang chi tiết việc làm để lấy Quy mô công ty, Kinh nghiệm, Ngày cập nhật & Tech stack
                    try:
                        driver.get(job_url)
                        time.sleep(2)
                        d_soup = BeautifulSoup(driver.page_source, "html.parser")
                        detail_text = d_soup.get_text(" ", strip=True)

                        # Quy mô công ty (VD: "Quy mô: 100 - 499 nhân viên")
                        size_match = re.search(
                            r"Quy mô\s*:?\s*(?:Từ\s*)?(\d[\d\.,]*\s*[-–~]\s*\d[\d\.,]*\s*nhân viên|(?:Trên|Dưới|Hơn)\s*\d[\d\.,]*\s*nhân viên|\d[\d\.,]*\s*\+?\s*nhân viên)",
                            detail_text,
                            re.I
                        )
                        if size_match:
                            size_raw = size_match.group(1)


                        # Kinh nghiệm (VD: "Kinh nghiệm: 1 - 2 năm", "Chưa có kinh nghiệm")
                        exp_match = re.search(
                            r"Kinh nghiệm\s*:?\s*(Chưa có kinh nghiệm|Không yêu cầu|Dưới 1 năm|\d+\s*[-–]\s*\d+\s*năm|\d+\+?\s*năm)",
                            detail_text,
                            re.I
                        )
                        if exp_match:
                            exp_raw = exp_match.group(1)

                        # Ngày cập nhật / Hạn nộp nếu có định dạng dd/mm/yyyy
                        posted_date = parse_posted_date(detail_text)
                    except Exception:
                        pass

                    jobs_data.append({
                        "job_title": job_title,
                        "job_level": extract_job_level(job_title),
                        "company_name": company_name,
                        "company_size": normalize_company_size(size_raw),
                        "location": location,
                        "experience_raw": exp_raw,
                        "experience_years": parse_experience_years(exp_raw),
                        "tech_stack": extract_tech_stack(detail_text),
                        "salary_min": s_min,
                        "salary_max": s_max,
                        "salary_avg": s_avg,
                        "job_url": job_url,
                        "posted_date": posted_date,
                        "script_date": today_str,
                    })

                added_count = len(jobs_data) - before_count
                print(f"   => [Tiến trình] Trang {page}: +{added_count} tin hợp lệ | Tổng cộng: {len(jobs_data)} tin")

            except Exception as e:
                print(f"[ERROR Timviec365] Trang {page}: {e}")

    print(f"-> Hoàn thành Tìm Việc 365: {len(jobs_data)} tin hợp lệ.")
    return jobs_data

# =====================================================================
# 5E. MODULE CÀO DỮ LIỆU 123JOB (IT PHẦN MỀM & IT PHẦN CỨNG)
# =====================================================================

def crawl_123job(driver, max_pages: int = 10):
    print("\n--- [6/6] BẮT ĐẦU CÀO 123JOB ---")
    jobs_data = []
    seen_urls = set()
    today_str = datetime.now().strftime("%Y-%m-%d")

    # 2 đường link danh mục IT Phần mềm & IT Phần cứng / Mạng trên 123job
    categories_url = [
        "https://123job.vn/tuyen-dung?cat=30&sort=top_related",
        "https://123job.vn/tuyen-dung?cat=29&sort=top_related",
        "https://123job.vn/tuyen-dung?sort=top_related&q=Developer",
        "https://123job.vn/tuyen-dung?q=l%E1%BA%ADp+tr%C3%ACnh+vi%C3%AAn&sort=top_related",
        "https://123job.vn/tuyen-dung?sort=top_related&q=software",
        "https://123job.vn/tuyen-dung?q=python&sort=top_related",
        "https://123job.vn/tuyen-dung?q=java&sort=top_related",
        "https://123job.vn/tuyen-dung?sort=top_related&q=data",
        "https://123job.vn/tuyen-dung?sort=top_related&q=ai",
        "https://123job.vn/tuyen-dung?q=tester&sort=top_related",
        "https://123job.vn/tuyen-dung?sort=top_related&q=business+analyst",
        "https://123job.vn/tuyen-dung?q=devops&sort=top_related",
    ]

    for base_url in categories_url:
        for page in range(1, max_pages + 1):
            url = base_url if page == 1 else f"{base_url}&page={page}"
            print(f"[123job] Đang tải trang {page}: {url}")
            before_count = len(jobs_data)

            try:
                driver.get(url)
                time.sleep(3.5)

                soup = BeautifulSoup(driver.page_source, "html.parser")
                # Tìm các link chi tiết việc làm trên 123job (dạng /viec-lam/ten-cong-viec-12345)
                a_tags = soup.find_all("a", href=re.compile(r"/viec-lam/[^/]+-\d+"))
                if not a_tags:
                    print(f"[123job] Hết tin tại trang {page}.")
                    break

                page_items = []
                for a_tag in a_tags:
                    title = a_tag.get("title") or a_tag.get_text(strip=True)
                    href = a_tag.get("href", "")
                    if not title or len(title) < 4:
                        continue

                    clean_href = href.split("?")[0]
                    if clean_href.startswith("/"):
                        clean_href = "https://123job.vn" + clean_href

                    if clean_href in seen_urls or not is_it_job(title):
                        continue

                    # Leo lên thẻ cha bao quanh card tin tuyển dụng để lấy mức lương & địa điểm
                    card = a_tag
                    for _ in range(5):
                        if card.parent:
                            card = card.parent
                            txt = card.get_text(" ", strip=True)
                            if any(k in txt.lower() for k in ["triệu", "usd", "thỏa thuận", "cạnh tranh", "vnđ"]):
                                break

                    card_text = card.get_text("\n", strip=True) if card else title
                    page_items.append((title, clean_href, card_text))
                    seen_urls.add(clean_href)

                for job_title, job_url, card_text in page_items:
                    # 1. Lọc mức lương (VD: "15 - 25 triệu", "Lên đến 30 triệu", "1000 - 2000 USD")
                    salary_match = re.search(
                        r"(\$?\d[\d,\.]*\s*[-–]\s*\$?\d[\d,\.]*\s*(?:USD|VNĐ|triệu|tr|\$)|(?:Lên đến|Trên|Dưới|Tới|Từ|Đến|Up to|From)\s*\$?\d[\d,\.]*\s*(?:USD|VNĐ|triệu|tr|\$))",
                        card_text,
                        re.I
                    )
                    salary_raw = salary_match.group(0) if salary_match else ""
                    s_min, s_max, s_avg = parse_salary(salary_raw)
                    if s_avg is None:
                        continue  # Bỏ qua tin "Thỏa thuận" hoặc ngoài khoảng 10 - 200 triệu

                    # Tách tên công ty và địa điểm từ thẻ ngoài
                    lines = [l.strip() for l in card_text.split("\n") if l.strip()]
                    company_name = "Unknown"
                    for idx, line in enumerate(lines):
                        if job_title in line and idx + 1 < len(lines):
                            company_name = lines[idx + 1]
                            break

                    location = normalize_location(card_text)
                    exp_raw = "1 năm"
                    size_raw = ""
                    posted_date = today_str
                    detail_text = card_text

                    # 2. Mở trang chi tiết việc làm để lấy Quy mô, Kinh nghiệm, Ngày đăng & Tech stack
                    try:
                        driver.get(job_url)
                        time.sleep(2)
                        d_soup = BeautifulSoup(driver.page_source, "html.parser")
                        detail_text = d_soup.get_text(" ", strip=True)

                        # Quy mô công ty (VD: "25 - 50" hoặc "25-50" dưới mục "Thông tin công ty")
                        company_size_raw = ""
                        comp_heading = d_soup.find(string=re.compile(r"Thông tin công ty", re.I))
                        if comp_heading:
                            curr = comp_heading.parent
                            # Leo tối đa 4 cấp thẻ cha để bao trọn cả tiêu đề lẫn nội dung chứa số nhân viên
                            for _ in range(4):
                                if not curr:
                                    break
                                box_text = curr.get_text(" ", strip=True)
                                # Tìm cụm số quy mô dạng "25 - 50", "25-50", "100 - 499" hoặc "500+" (loại trừ số điện thoại 9-11 chữ số)
                                m_size = re.search(r"(?<!\d)(\d{1,4}\s*[-–~]\s*\d{1,5}|\d{1,4}\s*\+)(?!\d)", box_text)
                                if m_size:
                                    company_size_raw = m_size.group(1)
                                    break
                                curr = curr.parent

                        company_size = normalize_company_size(company_size_raw)



                        # Kinh nghiệm (VD: "Kinh nghiệm: 2 năm", "Không yêu cầu kinh nghiệm")
                        exp_match = re.search(
                            r"Kinh nghiệm\s*:?\s*(Không yêu cầu|Chưa có kinh nghiệm|Dưới 1 năm|\d+\s*[-–]\s*\d+\s*năm|\d+\+?\s*năm)",
                            detail_text,
                            re.I
                        )
                        if exp_match:
                            exp_raw = exp_match.group(1)

                        # Ngày đăng / Cập nhật (dd/mm/yyyy)
                        # Lấy ngày đăng (hỗ trợ cả "Đăng: 2 ngày trước" lẫn "Ngày đăng: dd/mm/yyyy")
                        posted_date = parse_posted_date(detail_text)

                    except Exception:
                        pass

                    jobs_data.append({
                        "job_title": job_title,
                        "job_level": extract_job_level(job_title),
                        "company_name": company_name,
                        "company_size": normalize_company_size(company_size_raw),
                        "location": location,
                        "experience_raw": exp_raw,
                        "experience_years": parse_experience_years(exp_raw),
                        "tech_stack": extract_tech_stack(detail_text),
                        "salary_min": s_min,
                        "salary_max": s_max,
                        "salary_avg": s_avg,
                        "job_url": job_url,
                        "posted_date": posted_date,
                        "script_date": today_str,
                    })

                added_count = len(jobs_data) - before_count
                print(f"   => [Tiến trình] Trang {page}: +{added_count} tin hợp lệ | Tổng cộng: {len(jobs_data)} tin")

            except Exception as e:
                print(f"[ERROR 123job] Trang {page}: {e}")

    print(f"-> Hoàn thành 123job: {len(jobs_data)} tin hợp lệ.")
    return jobs_data

# =====================================================================
# 8. LƯU DỮ LIỆU RA FILE CSV CHUẨN 13 CỘT
# =====================================================================
def save_to_csv(all_jobs: list, output_path: str = "data/raw/Du_lieu_thu_thap_IT.csv"):
    if not all_jobs:
        print("[WARNING] Không thu thập được dữ liệu nào.")
        return

    df = pd.DataFrame(all_jobs)
    df["job_title"] = df["job_title"].apply(normalize_job_role)
    before_dedup = len(df)
    df = df.drop_duplicates(subset=["job_url"]).reset_index(drop=True)
    after_dedup = len(df)

    # Sắp xếp đúng thứ tự 13 cột 
    columns_13 = [
        "job_title", "job_level", "company_name", "company_size",
        "location", "experience_years", "tech_stack", "salary_min",
        "salary_max", "salary_avg", "job_url", "posted_date", "script_date"
    ]
    df = df[columns_13]
    # Tự tạo thư mục đích nếu chưa tồn tại
    output_dir = os.path.dirname(output_path)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        
    df.to_csv(output_path, index=False, encoding="utf-8-sig")
    print(f"\n[SUCCESS] Đã lưu {after_dedup} dòng dữ liệu sạch (lọc trùng {before_dedup - after_dedup} dòng) tại: {output_path}")
    print(df[["job_title", "job_level", "location", "salary_avg", "tech_stack"]].head(10).to_string(index=False))

if __name__ == "__main__":
    cv_jobs = crawl_careerviet(max_pages=20)

    driver = init_selenium_driver()
    try:
        topcv_jobs = crawl_topcv(driver, max_pages=20)
        vnw_jobs = crawl_vietnamworks(driver, max_pages=20)
    finally:
        driver.quit()

    driver_cl = init_selenium_driver()
    try:
        # 1. THÊM DÒNG NÀY ĐỂ CÀO VIỆC LÀM 24H
        vl24h_jobs = crawl_vieclam24h(driver_cl, max_pages=14)
    finally:
        driver_cl.quit()

    # ---> THÊM ĐOẠN NÀY ĐỂ CÀO TÌM VIỆC 365 <---
    driver_365 = init_selenium_driver()
    try:
        tv365_jobs = crawl_timviec365(driver_365, max_pages=10)
    finally:
        driver_365.quit()

    driver_123 = init_selenium_driver()
    try:
        job123_list = crawl_123job(driver_123, max_pages=10)
    finally:
        driver_123.quit()
    

    # 2. CỘNG THÊM tv365_jobs VÀO TỔNG DỮ LIỆU ĐỂ LƯU CHUNG VÀO FILE CSV
    total_jobs = cv_jobs + topcv_jobs + vnw_jobs + vl24h_jobs + tv365_jobs + job123_list
    output_file = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "raw", "Du_lieu_thu_thap_IT.csv")
    save_to_csv(total_jobs, output_path=output_file)
