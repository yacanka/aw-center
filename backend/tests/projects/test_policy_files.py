"""Exercise private policy file boundaries without document rendering or a database."""

import os

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings

from projects.policies.gokbey import control_gokbey_dcc
from tests.fixtures.filesystem import create_symlink
from tests.fixtures.policy import private_dcc_policy


class GokbeyPolicyFileTests(SimpleTestCase):
    def setUp(self):
        self.policy_path = self.enterContext(private_dcc_policy())

    def test_group_or_world_access_is_rejected_on_posix(self):
        if os.name != "posix":
            self.skipTest("POSIX mode validation; Windows uses operator-verified ACLs.")
        self.policy_path.chmod(0o644)
        with self.assertRaises(ImproperlyConfigured):
            control_gokbey_dcc({"Panels": []})

    def test_symlink_loop_is_reported_as_sanitized_policy_error(self):
        loop = self.policy_path.with_name("loop.json")
        create_symlink(loop, loop)
        with override_settings(GOKBEY_DCC_POLICY_FILE=str(loop)):
            with self.assertRaises(ImproperlyConfigured) as raised:
                control_gokbey_dcc({"Panels": []})
        self.assertNotIn(str(loop), str(raised.exception))
