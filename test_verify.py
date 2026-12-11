from pathlib import Path
import subprocess
import sys
import unittest


def landing_probe(succeeds, optimized):
    probe = """
import sys
import verify

verify.js = lambda _: '#bakery'
focus = iter(['bakery'] if sys.argv[1] == 'pass' else ['wrong-focus', 'reported-focus'])
verify.active = lambda: next(focus)
verify.run = lambda *args, **kwargs: 'continued'
print(verify.landing('bakery'))
"""
    flags = ["-O"] if optimized else []
    return subprocess.run(
        [sys.executable, "-E", "-B", *flags, "-c", probe, "pass" if succeeds else "fail"],
        cwd=Path(__file__).resolve().parent, capture_output=True, text=True, timeout=10,
    )


class VerifierRegression(unittest.TestCase):
    def test_landing_continues_when_focus_matches(self):
        for optimized in (False, True):
            with self.subTest(optimized=optimized):
                result = landing_probe(succeeds=True, optimized=optimized)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "continued\n")
                self.assertEqual(result.stderr, "")

    def test_landing_reports_wrong_focus(self):
        for optimized in (False, True):
            with self.subTest(optimized=optimized):
                result = landing_probe(succeeds=False, optimized=optimized)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(
                    result.stderr.splitlines()[-1:],
                    ["AssertionError: ('bakery', 'reported-focus')"],
                )


if __name__ == "__main__":
    unittest.main()
