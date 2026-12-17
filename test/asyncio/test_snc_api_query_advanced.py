# tests/asyncio/test_async_record_query_advanced.py
from contextlib import ExitStack
from unittest import IsolatedAsyncioTestCase

from pysnc.asyncio import AsyncServiceNowClient
from pysnc import ServiceNowClient
from ..constants import Constants
from ..utils import TempTestRecord, unique


class TestAsyncRecordQueryAdvanced(IsolatedAsyncioTestCase):
    c = Constants()

    async def test_join_query(self):
        # fixtures are created with the sync client since only the join query is under test
        fx_client = ServiceNowClient(self.c.server, self.c.credentials)
        self.addCleanup(fx_client.session.close)
        client = AsyncServiceNowClient(self.c.server, self.c.credentials)
        try:
            # our own manager of an active group, plus a non-manager that the join must exclude
            with ExitStack() as fixtures:
                manager = fixtures.enter_context(TempTestRecord(fx_client, 'sys_user', {'user_name': unique('pysnc_mgr')}))
                bystander = fixtures.enter_context(TempTestRecord(fx_client, 'sys_user', {'user_name': unique('pysnc_user')}))
                group = fixtures.enter_context(TempTestRecord(fx_client, 'sys_user_group', {
                    'name': unique('pysnc_group'), 'active': 'true', 'manager': manager.sys_id}))
                for fixture in (manager, bystander, group):
                    self.assertTrue(fixture.sys_id, 'failed to create fixture record')

                gr = await client.GlideRecord('sys_user')
                join_query = gr.add_join_query('sys_user_group', join_table_field='manager')
                join_query.add_query('active', 'true')
                self.assertEqual(
                    gr.get_encoded_query(),
                    'JOINsys_user.sys_id=sys_user_group.manager!active=true'
                )
                gr.add_query('sys_id', 'IN', f"{manager.sys_id},{bystander.sys_id}")
                await gr.query()
                self.assertEqual(gr.get_row_count(), 1)
                self.assertTrue(await gr.next())
                self.assertEqual(gr.sys_id, manager.sys_id)
        finally:
            await client.session.aclose()

    async def test_join_query_2(self):
        fx_client = ServiceNowClient(self.c.server, self.c.credentials)
        self.addCleanup(fx_client.session.close)
        client = AsyncServiceNowClient(self.c.server, self.c.credentials)
        try:
            # a throwaway role held by exactly three throwaway users
            with ExitStack() as fixtures:
                role = fixtures.enter_context(TempTestRecord(fx_client, 'sys_user_role', {'name': unique('pysnc_role')}))
                self.assertTrue(role.sys_id, 'failed to create fixture role')
                for _ in range(3):
                    user = fixtures.enter_context(TempTestRecord(fx_client, 'sys_user', {'user_name': unique('pysnc_user')}))
                    grant = fixtures.enter_context(TempTestRecord(fx_client, 'sys_user_has_role', {
                        'user': user.sys_id, 'role': role.sys_id}))
                    self.assertTrue(user.sys_id and grant.sys_id, 'failed to create fixture user/role grant')

                gr = await client.GlideRecord('sys_user')
                join_query = gr.add_join_query('sys_user_has_role', join_table_field='user')
                join_query.add_query('role', role.sys_id)
                self.assertEqual(
                    gr.get_encoded_query(),
                    f'JOINsys_user.sys_id=sys_user_has_role.user!role={role.sys_id}'
                )
                await gr.query()
                await gr.next()
                self.assertEqual(len(gr), 3)
        finally:
            await client.session.aclose()

    async def test_rl_query_manual(self):
        # simulate a left outer join by finding groups with admin-like roles
        client = AsyncServiceNowClient(self.c.server, self.c.credentials)
        try:
            gr = await client.GlideRecord('sys_user_group')
            gr.add_encoded_query('RLQUERYsys_group_has_role.group,>0,m2m^role.nameLIKEadmin^ENDRLQUERY')
            await gr.query()
            self.assertGreater(gr.get_row_count(), 2)
            self.assertLess(gr.get_row_count(), 8)
        finally:
            await client.session.aclose()

    async def test_rl_query_advanced(self):
        client = AsyncServiceNowClient(self.c.server, self.c.credentials)
        try:
            gr = await client.GlideRecord('sys_user_group')
            qc = gr.add_rl_query('sys_group_has_role', 'group', '>0', True)
            qc.add_query('role.name', 'LIKE', 'admin')
            self.assertEqual(
                gr.get_encoded_query(),
                'RLQUERYsys_group_has_role.group,>0,m2m^role.nameLIKEadmin^ENDRLQUERY'
            )
            await gr.query()
            self.assertGreater(gr.get_row_count(), 2)
            self.assertLess(gr.get_row_count(), 8)
        finally:
            await client.session.aclose()
