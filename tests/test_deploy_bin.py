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


# Recipe template: packages every (path, content, executable) entry of `files`
# and every (path, target) symlink of `links`.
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
            for path, target in {links}:
                os.symlink(target, os.path.join(self.package_folder, path))
    """)


def _create(name, files, links=(), requires=""):
    os.makedirs(name)
    save(os.path.join(name, "conanfile.py"),
         _CONANFILE.format(name=name, files=files, links=list(links), requires=requires))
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
        ("lib/liblinked.so.1", "versioned lib", True),
        ("libexec/realtool", "real tool", True),
        ("config.yaml", "config", False),
        ("config[prod].yaml", "name with pattern characters", False),
        ("other/skipped.yaml", "outside the searched folders", False),
        ("licenses/LICENSE", "hello license", False),
        ("licenses/third_party/LICENSE-x", "x license", False),
        ("README.md", "hello readme", False),
        ("UserGuide.md", "hello guide", False),
    ], links=[
        ("lib/liblinked.so", "liblinked.so.1"),
        ("bin/linkedtool", "../libexec/realtool"),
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
        "liblinked.so",
        "liblinked.so.1",
        "linkedtool",
        "config.yaml",
        "config[prod].yaml",
        "licenses/LICENSE",
        "licenses/third_party/LICENSE-x",
        "licenses/LICENSE-dep",
        "README.md",
        "UserGuide.md",
    }
    assert os.access(os.path.join("out", "tool"), os.X_OK)
    # A link stays a link when the file it points to is deployed next to it.
    assert os.readlink(os.path.join("out", "liblinked.so")) == "liblinked.so.1"
    # A link to a file that is not deployed becomes that file.
    linkedtool = os.path.join("out", "linkedtool")
    assert not os.path.islink(linkedtool)
    assert load(linkedtool) == "real tool"
    assert os.access(linkedtool, os.X_OK)
    # The docs are the ones of the requested package, not of its dependency.
    assert load(os.path.join("out", "README.md")) == "hello readme"
