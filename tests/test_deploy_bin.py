import tempfile
import textwrap
import os

import pytest

from tools import save, load, run


@pytest.fixture(autouse=True)
def conan_test():
    old_env = dict(os.environ)
    env_vars = {"CONAN_HOME": tempfile.mkdtemp(suffix='conans')}
    os.environ.update(env_vars)
    current = tempfile.mkdtemp(suffix="conans")
    cwd = os.getcwd()
    os.chdir(current)
    try:
        yield
    finally:
        os.chdir(cwd)
        os.environ.clear()
        os.environ.update(old_env)


# Recipe template: packages every (path, content, executable) entry of `files`.
_CONANFILE = textwrap.dedent("""
    from conan import ConanFile
    from conan.tools.files import save
    import os


    class Pkg(ConanFile):
        name = "{name}"
        version = "0.1"
        {requires}

        def package(self):
            for path, content, executable in {files}:
                dst = os.path.join(self.package_folder, path)
                save(self, dst, content)
                if executable:
                    os.chmod(dst, 0o755)
    """)


def _create(name, files, requires=""):
    os.makedirs(name)
    save(os.path.join(name, "conanfile.py"),
         _CONANFILE.format(name=name, files=files, requires=requires))
    run(f"conan create {name}")


def test_deploy_bin():
    repo = os.path.join(os.path.dirname(__file__), "..")
    run(f"conan config install {repo}")
    run("conan profile detect")

    _create("dep", [
        ("bin/deptool", "dep tool", True),
        ("licenses/LICENSE-dep", "dep license", False),
        ("README.md", "dep readme", False),
    ])
    _create("hello", [
        ("bin/tool", "tool", True),
        ("bin/notes.txt", "not runnable", False),
        ("bin/nested/inner", "below a bindir", True),
        ("lib/libhello.so", "lib", False),
        ("lib/libhello.a", "static lib", False),
        ("driver/hello.ko", "module", False),
        ("config.yaml", "config", False),
        ("other/skipped.yaml", "outside the searched folders", False),
        ("licenses/LICENSE", "hello license", False),
        ("licenses/third_party/LICENSE-x", "x license", False),
        ("README.md", "hello readme", False),
        ("UserGuide.md", "hello guide", False),
    ], requires='requires = "dep/0.1"')

    run("conan install --requires hello/0.1 --deployer=bin_deployer -of out")

    # Conan adds its own env scripts (conanrun.sh, ...) to the output folder.
    deployed = set()
    for root, _, files in os.walk("out"):
        for f in files:
            rel = os.path.relpath(os.path.join(root, f), "out")
            if not (f.startswith("conan") or f.startswith("deactivate_")):
                deployed.add(rel.replace(os.sep, "/"))

    assert deployed == {
        "tool",
        "deptool",
        "libhello.so",
        "hello.ko",
        "config.yaml",
        "licenses/LICENSE",
        "licenses/third_party/LICENSE-x",
        "licenses/LICENSE-dep",
        "README.md",
        "UserGuide.md",
    }
    assert os.access(os.path.join("out", "tool"), os.X_OK)
    # The docs are the ones of the requested package, not of its dependency.
    assert load(os.path.join("out", "README.md")) == "hello readme"
