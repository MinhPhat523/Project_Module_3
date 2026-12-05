import unittest
import tempfile
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import crawl_jobs
from bs4 import BeautifulSoup
from crawl_jobs import (
    build_topcv_search_page_url,
    is_topcv_access_blocked,
    normalize_topcv_job_url,
)


class TopCVCrawlerHelperTests(unittest.TestCase):
    def test_page_url_replaces_existing_page_and_preserves_filters(self):
        url = build_topcv_search_page_url(
            "https://www.topcv.vn/search?keyword=c%2B%2B&page=4",
            2,
        )
        parts = urlsplit(url)

        self.assertEqual(parts.path, "/search")
        self.assertEqual(parse_qs(parts.query), {"keyword": ["c++"], "page": ["2"]})

    def test_page_url_formats_page_placeholder(self):
        self.assertEqual(
            build_topcv_search_page_url("https://www.topcv.vn/search?page={page}", 3),
            "https://www.topcv.vn/search?page=3",
        )

    def test_job_url_removes_tracking_query_and_fragment(self):
        self.assertEqual(
            normalize_topcv_job_url("/viec-lam/backend/123.html?ref=search#details"),
            "https://www.topcv.vn/viec-lam/backend/123.html",
        )

    def test_access_block_page_is_detected(self):
        self.assertTrue(
            is_topcv_access_blocked(
                "Just a moment...",
                "<html><body>Please wait</body></html>",
            )
        )

    def test_normal_job_page_is_not_marked_blocked(self):
        self.assertFalse(
            is_topcv_access_blocked(
                "Backend Developer",
                "<html><body>Build and maintain backend services.</body></html>",
            )
        )

    def test_crawler_stops_when_pagination_repeats_a_page(self):
        listing = BeautifulSoup(
            '<div class="job-item-search-result"><h3><a href="/viec-lam/backend/123.html">'
            "Backend Developer</a></h3></div>",
            "html.parser",
        )

        class FakeDriver:
            def quit(self):
                pass

        with tempfile.TemporaryDirectory() as output_dir:
            with (
                patch.object(crawl_jobs, "HAS_SELENIUM", True),
                patch.object(crawl_jobs, "RAW_DATA_DIR", output_dir),
                patch.object(crawl_jobs, "SEARCH_QUERIES", [("Backend", "https://www.topcv.vn/search?keyword=backend")]),
                patch.object(crawl_jobs, "create_headless_driver", return_value=FakeDriver()),
                patch.object(crawl_jobs, "fetch_soup_clean", return_value=listing) as fetch,
                patch.object(crawl_jobs.time, "sleep"),
            ):
                crawl_jobs.crawl_topcv_automated(max_pages=5, target_rows=10, workers=1)

        self.assertEqual(fetch.call_count, 2)

    def test_crawler_stops_after_topcv_blocks_access(self):
        class FakeDriver:
            def quit(self):
                pass

        with tempfile.TemporaryDirectory() as output_dir:
            with (
                patch.object(crawl_jobs, "HAS_SELENIUM", True),
                patch.object(crawl_jobs, "RAW_DATA_DIR", output_dir),
                patch.object(
                    crawl_jobs,
                    "SEARCH_QUERIES",
                    [
                        ("Backend", "https://www.topcv.vn/search?keyword=backend"),
                        ("Python", "https://www.topcv.vn/search?keyword=python"),
                    ],
                ),
                patch.object(crawl_jobs, "create_headless_driver", return_value=FakeDriver()),
                patch.object(
                    crawl_jobs,
                    "fetch_soup_clean",
                    side_effect=crawl_jobs.TopCVAccessBlockedError("blocked"),
                ) as fetch,
            ):
                crawl_jobs.crawl_topcv_automated(max_pages=5, target_rows=10, workers=1)

        self.assertEqual(fetch.call_count, 1)

    def test_crawl_from_saved_html_extracts_valid_it_jobs_and_drops_no_tech_skill(self):
        listing_html = """
        <html><body>
          <div class="job-item-search-result">
            <h3><a href="https://www.topcv.vn/viec-lam/senior-python-backend/111.html?ref=1">Senior Python Backend Developer</a></h3>
            <div class="salary">25 - 35 triệu</div>
            <div class="company"><a href="#">FPT Software</a></div>
            <div class="exp">3 năm</div>
            <div class="location">Hà Nội</div>
            <span class="tag">Giao tiếp</span>
            <span class="tag">Docker</span>
          </div>
          <div class="job-item-search-result">
            <h3><a href="https://www.topcv.vn/viec-lam/nhan-vien-it-ho-tro/222.html">Chuyên viên hỗ trợ khách hàng</a></h3>
            <div class="salary">10 - 15 triệu</div>
            <div class="company"><a href="#">Công ty ABC</a></div>
            <div class="exp">1 năm</div>
            <div class="location">Hồ Chí Minh</div>
            <span class="tag">Giải quyết vấn đề</span>
          </div>
        </body></html>
        """
        with tempfile.TemporaryDirectory() as tmpdir:
            import os
            html_dir = os.path.join(tmpdir, "html")
            raw_dir = os.path.join(tmpdir, "raw")
            os.makedirs(html_dir)
            with open(os.path.join(html_dir, "page1.html"), "w", encoding="utf-8") as f:
                f.write(listing_html)

            with patch.object(crawl_jobs, "RAW_DATA_DIR", raw_dir):
                jobs = crawl_jobs.crawl_from_saved_html(
                    html_dir=html_dir,
                    target_rows=10,
                    output_filename="out.csv",
                    overwrite=True,
                )

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["job_url"], "https://www.topcv.vn/viec-lam/senior-python-backend/111.html")
        self.assertEqual(jobs[0]["location"], "Hà Nội")
        self.assertEqual(jobs[0]["salary_mean"], 30.0)
        self.assertIn("Python", jobs[0]["tech_stack"])
        self.assertIn("Docker", jobs[0]["tech_stack"])
        self.assertNotIn("Giao tiếp", jobs[0]["tech_stack"])

    def test_parse_location_normalizes_districts_to_parent_cities(self):
        self.assertEqual(crawl_jobs.parse_location("Quận Bảy"), "Hồ Chí Minh")
        self.assertEqual(crawl_jobs.parse_location("Quận Nam Từ Liêm"), "Hà Nội")
        self.assertEqual(crawl_jobs.parse_location("Thanh Khê"), "Đà Nẵng")
        self.assertEqual(crawl_jobs.parse_location("Hcmc"), "Hồ Chí Minh")
        self.assertEqual(crawl_jobs.parse_location("Quốc Tế"), "Nước ngoài")
        self.assertEqual(crawl_jobs.parse_location("Long Thành"), "Đồng Nai")
        self.assertEqual(crawl_jobs.parse_location("Chuỗi rác | Tây Ninh | 10 triệu"), "Tây Ninh")

    def test_parse_experience_years_converts_months_and_rejects_company_history_outliers(self):
        self.assertEqual(crawl_jobs.parse_experience_years("6 tháng"), 0.5)
        self.assertEqual(crawl_jobs.parse_experience_years("12 tháng"), 1.0)
        self.assertEqual(crawl_jobs.parse_experience_years("6 - 12 tháng"), 0.75)
        self.assertEqual(crawl_jobs.parse_experience_years("1 năm 6 tháng"), 1.5)
        self.assertEqual(crawl_jobs.parse_experience_years("OccupationalExperienceRequirements, 12"), 1.0)
        self.assertEqual(crawl_jobs.parse_experience_years("OccupationalExperienceRequirements, 24"), 2.0)
        self.assertEqual(crawl_jobs.parse_experience_years("12 tháng lương"), 0.0)
        self.assertEqual(
            crawl_jobs.parse_experience_years(
                "",
                "Chuyên viên phát triển phần mềm",
                "Ngân hàng có 100 năm kinh nghiệm trong lĩnh vực tài chính",
            ),
            0.0,
        )
        self.assertEqual(
            crawl_jobs.parse_experience_years("", "Backend Developer", ""),
            0.0,
        )

    def test_job_level_and_company_size_default_to_unknown_when_missing(self):
        self.assertEqual(crawl_jobs.parse_job_level("Backend Developer"), "Unknown")
        self.assertEqual(crawl_jobs.parse_job_level("Backend Developer", 0.0), "Unknown")
        self.assertEqual(crawl_jobs.parse_job_level("Backend Developer", 0.5), "Unknown")
        self.assertEqual(crawl_jobs.parse_job_level("Fresher Backend Developer", 0.0), "Fresher")
        self.assertEqual(crawl_jobs.parse_job_level("Backend Developer", 0.0, "Trưởng nhóm"), "Lead")
        self.assertEqual(crawl_jobs.parse_job_level("Backend Developer", 3.0), "Middle")

        self.assertEqual(crawl_jobs.parse_company_size_tier(None, "Công ty ABC"), "Unknown")
        self.assertEqual(crawl_jobs.parse_company_size_tier("", "Công ty XYZ"), "Unknown")
        self.assertEqual(crawl_jobs.parse_company_size_tier("100 - 200 nhân viên", "Công ty ABC"), "Medium")
        self.assertEqual(crawl_jobs.parse_company_size_tier(None, "FPT Software"), "Very Large")


if __name__ == "__main__":
    unittest.main()
