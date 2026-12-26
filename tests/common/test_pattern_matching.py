"""Tests for pattern matching and regex factory."""

import re

import pytest

from archunitpython.common.pattern_matching import (
    extract_filename,
    matches_all_patterns,
    matches_any_pattern,
    matches_pattern,
    matches_pattern_classname,
    normalize_path,
    path_without_filename,
)
from archunitpython.common.regex_factory import RegexFactory


class TestNormalizePath:
    def test_forward_slashes_unchanged(self):
        assert normalize_path("src/models/user.py") == "src/models/user.py"

    def test_backslashes_converted(self):
        assert normalize_path("src\\models\\user.py") == "src/models/user.py"

    def test_mixed_slashes(self):
        assert normalize_path("src\\models/user.py") == "src/models/user.py"

    def test_empty_string(self):
        assert normalize_path("") == ""


class TestExtractFilename:
    def test_simple_path(self):
        assert extract_filename("src/models/user.py") == "user.py"

    def test_windows_path(self):
        assert extract_filename("src\\models\\user.py") == "user.py"

    def test_just_filename(self):
        assert extract_filename("user.py") == "user.py"

    def test_deep_path(self):
        assert extract_filename("a/b/c/d/e.py") == "e.py"


class TestPathWithoutFilename:
    def test_simple_path(self):
        assert path_without_filename("src/models/user.py") == "src/models"

    def test_windows_path(self):
        assert path_without_filename("src\\models\\user.py") == "src/models"

    def test_just_filename(self):
        assert path_without_filename("user.py") == ""

    def test_deep_path(self):
        assert path_without_filename("a/b/c/d/e.py") == "a/b/c/d"


class TestGlobstar:
    """Globs follow globstar semantics: ``**`` spans zero or more whole segments."""

    @pytest.mark.parametrize(
        ("pattern", "folder", "matches"),
        [
            # The README's quick-start pattern also selects files directly in the folder.
            ("**/presentation/**", "/repo/src/app/presentation", True),
            ("**/presentation/**", "/repo/src/app/presentation/views", True),
            ("**/presentation/**", "/repo/src/app/presentation_old", False),
            ("**/presentation/**", "/repo/src/app/legacy_presentation", False),
            ("**/domain/**", "/repo/src/shop/domain", True),
            ("**/domain/**", "/repo/src/shop/subdomain/models", False),
            ("**/api", "/repo/src/api", True),
            ("**/api", "/repo/src/myapi", False),
            ("src/services", "/repo/src/services", True),
            ("src/services", "/repo/mysrc/services", False),
        ],
    )
    def test_folder_globs(self, pattern, folder, matches):
        filter_ = RegexFactory.folder_matcher(pattern)
        assert matches_pattern(f"{folder}/module.py", filter_) is matches

    @pytest.mark.parametrize(
        ("pattern", "path", "matches"),
        [
            ("src/app/api/**/*.py", "/repo/src/app/api/handler.py", True),
            ("src/app/api/**/*.py", "/repo/src/app/api/v1/deep/handler.py", True),
            ("src/app/api/**/*.py", "/repo/src/app/apis/handler.py", False),
            ("src/*.py", "/repo/src/app.py", True),
            ("src/*.py", "/repo/src/app/main.py", False),
            ("src/**", "/repo/src/a/b.py", True),
            ("src/**", "/repo/mysrc/a/b.py", False),
            ("a/**/**/b.py", "/repo/a/b.py", True),
            ("**/test_?.py", "/repo/tests/test_a.py", True),
            ("**/test_?.py", "/repo/tests/test_ab.py", False),
            ("/repo/src/**", "/repo/src/a.py", True),
            ("/repo/src/**", "/other/repo/src/a.py", False),
        ],
    )
    def test_path_globs(self, pattern, path, matches):
        assert matches_pattern(path, RegexFactory.path_matcher(pattern)) is matches

    @pytest.mark.parametrize(
        ("pattern", "filename", "matches"),
        [
            ("service.py", "service.py", True),
            ("service.py", "user_service.py", False),
            ("*_service.py", "user_service.py", True),
            ("test_*.py", "test_orders.py", True),
            ("test_*.py", "my_test_orders.py", False),
            ("[!_]*.py", "orders.py", True),
            ("[!_]*.py", "_private.py", False),
            ("[ab].py", "a.py", True),
            ("[ab].py", "c.py", False),
        ],
    )
    def test_filename_globs(self, pattern, filename, matches):
        filter_ = RegexFactory.filename_matcher(pattern)
        assert matches_pattern(f"/repo/src/{filename}", filter_) is matches

    def test_no_wildcard_crosses_a_segment(self):
        assert not matches_pattern("/repo/a/b", RegexFactory.path_matcher("a?b"))
        assert not matches_pattern("/repo/a/b", RegexFactory.path_matcher("a*b"))
        assert not matches_pattern("/repo/a/b", RegexFactory.path_matcher("a[!x]b"))

    def test_class_name_globs_match_the_whole_name(self):
        assert matches_pattern_classname("UserService", "", RegexFactory.classname_matcher("User*"))
        assert not matches_pattern_classname(
            "AdminUser", "", RegexFactory.classname_matcher("User*")
        )
        assert matches_pattern_classname(
            "UserServiceImpl", "", RegexFactory.classname_matcher("*Service*")
        )

    def test_the_compiled_regex_is_the_same_on_every_python_version(self):
        assert RegexFactory.folder_matcher("**/domain/**").regexp.pattern == (
            r"(?:^|/)(?:.*/)?domain(?:/.*)?\Z"
        )
        assert RegexFactory.path_matcher("src/**/*.py").regexp.pattern == (
            r"(?:^|/)src/(?:.*/)?[^/]*\.py\Z"
        )


class TestModuleMatcher:
    """External module patterns match whole dotted names and their submodules."""

    @pytest.mark.parametrize(
        ("pattern", "module", "matches"),
        [
            ("requests", "requests", True),
            ("requests", "requests.adapters", True),
            ("requests", "grequests", False),
            ("requests", "requests_toolbelt", False),
            ("sqlalchemy", "sqlalchemy.orm", True),
            ("sqlalchemy.orm", "sqlalchemy", False),
            ("sqlalchemy.orm", "sqlalchemy.orm.session", True),
            ("shop", "shop.api.routes", True),
            ("shop", "shop_admin", False),
            ("shop*", "shop_admin.views", True),
            ("shop*", "myshop", False),
            ("*requests*", "grequests", True),
            ("**.models", "app.models.user", True),
            ("**.models", "appmodels", False),
        ],
    )
    def test_module_globs(self, pattern, module, matches):
        filter_ = RegexFactory.module_matcher(pattern)
        assert filter_.options.target == "module"
        assert matches_pattern(module, filter_) is matches

    def test_a_regex_is_searched_in_the_module_name(self):
        filter_ = RegexFactory.module_matcher(re.compile(r"^g?requests$"))
        assert matches_pattern("grequests", filter_)
        assert not matches_pattern("requests.adapters", filter_)


class TestRegexFactory:
    def test_filename_matcher_glob(self):
        f = RegexFactory.filename_matcher("*.py")
        assert f.options.target == "filename"
        assert matches_pattern("src/service.py", f)
        assert not matches_pattern("src/service.ts", f)

    def test_filename_matcher_regex(self):
        f = RegexFactory.filename_matcher(re.compile(r".*Service.*\.py"))
        assert matches_pattern("src/UserService.py", f)
        assert not matches_pattern("src/user_model.py", f)

    def test_filename_matcher_service_pattern(self):
        f = RegexFactory.filename_matcher("*Service*")
        assert matches_pattern("src/UserService.py", f)
        assert matches_pattern("src/services/ServiceA.py", f)
        assert not matches_pattern("src/user_model.py", f)

    def test_classname_matcher(self):
        f = RegexFactory.classname_matcher("*Service*")
        assert f.options.target == "classname"

    def test_folder_matcher(self):
        f = RegexFactory.folder_matcher("src/models*")
        assert f.options.target == "path-no-filename"
        assert matches_pattern("src/models/user.py", f)
        assert not matches_pattern("src/controllers/user.py", f)

    def test_path_matcher(self):
        f = RegexFactory.path_matcher("src/*/user.py")
        assert f.options.target == "path"
        assert matches_pattern("src/models/user.py", f)
        assert not matches_pattern("src/models/product.py", f)

    def test_exact_file_matcher(self):
        f = RegexFactory.exact_file_matcher("src/models/user.py")
        assert matches_pattern("src/models/user.py", f)
        assert not matches_pattern("src/models/user.py/extra", f)
        assert not matches_pattern("prefix/src/models/user.py", f)

    def test_exact_file_matcher_windows_path(self):
        f = RegexFactory.exact_file_matcher("src\\models\\user.py")
        assert matches_pattern("src/models/user.py", f)

    def test_folder_matcher_wildcard(self):
        f = RegexFactory.folder_matcher("src/**/services")
        assert matches_pattern("src/app/services/service.py", f)

    def test_path_matcher_double_star(self):
        f = RegexFactory.path_matcher("src/**/*.py")
        assert matches_pattern("src/models/user.py", f)
        assert matches_pattern("src/deep/nested/file.py", f)


class TestMatchesPattern:
    def test_filename_target(self):
        f = RegexFactory.filename_matcher("*.py")
        assert matches_pattern("src/file.py", f)
        assert not matches_pattern("src/file.txt", f)

    def test_path_target(self):
        f = RegexFactory.path_matcher("src/*.py")
        assert matches_pattern("src/file.py", f)
        assert not matches_pattern("tests/file.py", f)

    def test_path_no_filename_target(self):
        f = RegexFactory.folder_matcher("src/models*")
        assert matches_pattern("src/models/file.py", f)
        assert not matches_pattern("src/controllers/file.py", f)


class TestMatchesPatternClassname:
    def test_classname_target(self):
        f = RegexFactory.classname_matcher("*Service*")
        assert matches_pattern_classname("UserService", "src/service.py", f)
        assert not matches_pattern_classname("UserModel", "src/model.py", f)

    def test_filename_target_for_class(self):
        f = RegexFactory.filename_matcher("*service*")
        assert matches_pattern_classname("Anything", "src/user_service.py", f)
        assert not matches_pattern_classname("Anything", "src/user_model.py", f)


class TestMatchesAllPatterns:
    def test_all_match(self):
        filters = [
            RegexFactory.path_matcher("src/*"),
            RegexFactory.filename_matcher("*.py"),
        ]
        assert matches_all_patterns("src/file.py", filters)

    def test_one_fails(self):
        filters = [
            RegexFactory.path_matcher("src/*"),
            RegexFactory.filename_matcher("*.ts"),
        ]
        assert not matches_all_patterns("src/file.py", filters)

    def test_empty_filters(self):
        assert matches_all_patterns("anything", [])


class TestMatchesAnyPattern:
    def test_one_matches(self):
        filters = [
            RegexFactory.path_matcher("tests/*"),
            RegexFactory.path_matcher("src/*"),
        ]
        assert matches_any_pattern("src/file.py", filters)

    def test_none_match(self):
        filters = [
            RegexFactory.path_matcher("tests/*"),
            RegexFactory.path_matcher("lib/*"),
        ]
        assert not matches_any_pattern("src/file.py", filters)

    def test_empty_filters(self):
        assert not matches_any_pattern("anything", [])
