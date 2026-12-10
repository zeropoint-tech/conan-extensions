"""Conan deployer that collects the runnable files of a package and its dependencies.

Everything lands flat in the deploy output folder:

- from every dependency: the executables and the .so/.ko/.yaml files found
  directly in its bindirs, its libdirs, a "driver" folder and the package root;
- from every dependency: the content of its "licenses" folder, into "licenses/";
- from the requested packages only: the docs at the package root
  (see _PACKAGE_DOCS).

A symlink is deployed as a symlink when the file it points to is deployed too,
as with libfoo.so -> libfoo.so.1.  Otherwise the file it points to is deployed
under the name of the link.

Used as `conan install --requires <ref> -of <folder> -d bin_deployer`.
"""
import os
import shutil

from conan.tools.files import copy

# Files that are not executable but are still collected.
_EXTRA_SUFFIXES = (".so", ".ko", ".yaml")
# Docs a package may ship at the root of its package folder.
_PACKAGE_DOCS = ("README.md", "UserGuide.md")
# Folders searched in every package, on top of its bindirs and libdirs.
_EXTRA_DIRS = ("driver", ".")


def _candidate_dirs(dep):
    """bin/lib dirs declared by the dependency, if any."""
    dirs = []
    cpp_info = getattr(dep, "cpp_info", None)
    if cpp_info is not None:
        # The plural *dirs lists are used because the singular bindir/libdir
        # raise when the list is empty.
        dirs += list(getattr(cpp_info, "bindirs", None) or [])
        dirs += list(getattr(cpp_info, "libdirs", None) or [])
    return dirs


def _should_collect(path, name):
    if not os.path.isfile(path):
        return False
    return os.access(path, os.X_OK) or name.endswith(_EXTRA_SUFFIXES)


def _copy_flat(src, output_folder, deployed):
    """Copy src into output_folder under its own name, a symlink as a symlink,
    and record it in deployed (destination -> source).

    The file is copied by its exact name: a pattern-based copy would skip names
    that hold pattern characters, like "config[prod].yaml".
    """
    dst = os.path.join(output_folder, os.path.basename(src))
    # An existing symlink is removed first, so the copy cannot write through it.
    if os.path.lexists(dst):
        os.remove(dst)
    shutil.copy2(src, dst, follow_symlinks=False)
    deployed[dst] = src


def _resolves_inside(link, folder):
    """True if link is a relative symlink to an existing file inside folder."""
    if os.path.isabs(os.readlink(link)):
        return False
    target = os.path.realpath(link)
    return os.path.exists(target) and target.startswith(os.path.realpath(folder) + os.sep)


def _replace_dangling_links(output_folder, deployed):
    """Replace every deployed symlink that does not resolve inside
    output_folder with a copy of the file it points to in its package."""
    dangling = [dst for dst in deployed
                if os.path.islink(dst) and not _resolves_inside(dst, output_folder)]
    for dst in dangling:
        os.remove(dst)
        shutil.copy2(deployed[dst], dst)


# USE **KWARGS to be robust against changes
def deploy(graph, output_folder, **kwargs):
    conanfile = graph.root.conanfile
    os.makedirs(output_folder, exist_ok=True)
    # Destination -> source of every file copied flat into output_folder.
    deployed = {}

    for _ref, dep in conanfile.dependencies.items():
        if dep.package_folder is None:
            continue
        for subdir in _candidate_dirs(dep) + list(_EXTRA_DIRS):
            search_dir = os.path.join(dep.package_folder, subdir)
            if not os.path.isdir(search_dir):
                continue
            for name in os.listdir(search_dir):
                src = os.path.join(search_dir, name)
                if _should_collect(src, name):
                    _copy_flat(src, output_folder, deployed)

        # The package's own and third-party license texts.
        licenses_dir = os.path.join(dep.package_folder, "licenses")
        if os.path.isdir(licenses_dir):
            copy(conanfile, "*", licenses_dir, os.path.join(output_folder, "licenses"))

    # Docs come from the requested packages only: their dependencies may ship
    # a README.md too, and that one would overwrite it.
    for _ref, dep in conanfile.dependencies.direct_host.items():
        if dep.package_folder is None:
            continue
        for doc in _PACKAGE_DOCS:
            src = os.path.join(dep.package_folder, doc)
            if os.path.isfile(src):
                _copy_flat(src, output_folder, deployed)

    _replace_dangling_links(output_folder, deployed)
