from contextlib import ExitStack
from unittest import IsolatedAsyncioTestCase

from pysnc.asyncio import AsyncServiceNowClient
from pysnc import ServiceNowClient
from ..constants import Constants
from ..utils import TempTestRecord, unique
from pysnc.record import GlideElement


class TestAsyncRecordFields(IsolatedAsyncioTestCase):
    c = Constants()

    async def asyncSetUp(self):
        self.client = AsyncServiceNowClient(self.c.server, self.c.credentials)

    async def asyncTearDown(self):
        await self.client.session.aclose()
        self.client = None

    async def test_field_limit(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.fields = 'sys_id,name'
        r = await gr.get('6816f79cc0a8016401c5a33be04be441')

        print(gr.serialize())
        self.assertEqual(r, True)
        sobj = gr.serialize()
        self.assertIn('sys_id', sobj)
        self.assertNotIn('sys_created_on', sobj)

    async def test_field_limit_query(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.limit = 1
        gr.fields = 'sys_id,name'
        await gr.query()
        await gr.next()

        print(gr.serialize())
        sobj = gr.serialize()
        self.assertIn('sys_id', sobj)
        self.assertNotIn('sys_created_on', sobj)

    async def test_field_bool(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.fields = 'sys_id,active'
        await gr.get('6816f79cc0a8016401c5a33be04be441')

        print(gr.serialize())
        self.assertEqual(gr.active, 'true')

    async def test_field_access(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.fields = 'sys_id,name'
        await gr.get('6816f79cc0a8016401c5a33be04be441')

        print(gr.serialize())

        name = 'System Administrator'
        self.assertEqual(gr.name, name)
        self.assertEqual(gr.get_value('name'), name)
        self.assertEqual(gr.get_display_value('name'), name)

    async def test_field_contains(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.fields = 'sys_id,name'
        await gr.get('6816f79cc0a8016401c5a33be04be441')
        print(gr.serialize())
        self.assertTrue('name' in gr)
        self.assertFalse('whatever' in gr)

    async def test_field_set(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.fields = 'sys_id,name'
        await gr.get('6816f79cc0a8016401c5a33be04be441')
        print(gr.serialize())
        name = 'System Administrator'
        self.assertEqual(gr.name, name)
        gr.name = 'Whatever'
        self.assertEqual(gr.name, 'Whatever')
        gr.set_value('name', 'Test')
        self.assertEqual(gr.name, 'Test')
        self.assertEqual(gr.get_value('name'), 'Test')

    async def test_field_set_init(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.initialize()
        name = 'System Administrator'
        gr.name = name
        self.assertEqual(gr.name, name)
        gr.set_value('name', 'Test')
        self.assertEqual(gr.name, 'Test')
        self.assertEqual(gr.get_value('name'), 'Test')

    async def test_fields(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.fields = ['sys_id']
        gr.limit = 4
        await gr.query()
        count = 0
        while await gr.next():
            count += 1
            assert len(gr._current().keys()) == 1
        self.assertEqual(count, 4)

    async def test_field_getter(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.fields = ['sys_id']
        self.assertEqual(gr.fields, ['sys_id'])

    async def test_field_all(self):
        gr = await self.client.GlideRecord('sys_user')
        self.assertIsNone(gr.fields)
        await gr.query()
        self.assertIsNotNone(gr.fields)

    async def test_field_getter_query(self):
        gr = await self.client.GlideRecord('sys_user')
        self.assertIsNone(gr.fields)
        gr.limit = 1
        await gr.query()
        self.assertIsNotNone(gr.fields)
        self.assertGreater(len(gr.fields), 10)
        await gr.next()
        print(gr.fields)
        self.assertGreater(len(gr.fields), 10)

    async def test_boolean(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.fields = ['sys_id', 'active']
        await gr.query()
        self.assertTrue(await gr.next())
        # as a string, because that's the actual JSON response value
        self.assertEqual(gr.active, 'true')
        self.assertEqual(gr.get_value('active'), 'true')
        self.assertEqual(gr.get_display_value('active'), 'true')
        self.assertEqual(gr.get_element('active'), 'true')
        self.assertTrue(bool(gr.active))
        if not gr.active:
            assert 'should have been true'
        gr.active = 'false'
        print(repr(gr.active))
        self.assertFalse(bool(gr.active))
        if gr.active:
            assert 'should have been false'

    async def test_attrs(self):
        gr = await self.client.GlideRecord('sys_user')
        r = await gr.get('6816f79cc0a8016401c5a33be04be441')
        self.assertEqual(r, True)
        self.assertEqual(gr.sys_id, '6816f79cc0a8016401c5a33be04be441')
        self.assertEqual(gr.get_value('sys_id'), '6816f79cc0a8016401c5a33be04be441')
        self.assertEqual(gr.get_display_value('user_password'), '********')

    async def test_attrs_nil(self):
        gr = await self.client.GlideRecord('sys_user')
        r = await gr.get('6816f79cc0a8016401c5a33be04be441')
        self.assertEqual(r, True)
        self.assertIsNotNone(gr.get_element('sys_id'))
        self.assertIsNone(gr.get_element('asdf'))
        self.assertFalse(gr.get_element('sys_id').nil())
        self.assertFalse(gr.sys_id.nil())
        gr.sys_id = ''
        self.assertTrue(gr.get_element('sys_id').nil())
        self.assertTrue(gr.sys_id.nil())

    async def test_attrs_changes_existing_record(self):
        gr = await self.client.GlideRecord('sys_user')
        r = await gr.get('6816f79cc0a8016401c5a33be04be441')
        self.assertEqual(r, True)
        self.assertIsNotNone(gr.get_element('sys_id'))
        self.assertIsNone(gr.get_element('asdf'))
        self.assertEqual(gr.get_element('sys_id').changes(), False)
        gr.sys_id = '1234'
        self.assertEqual(gr.get_element('sys_id').changes(), True)

    async def test_attrs_changes_initialized(self):
        gr = await self.client.GlideRecord('sys_user')
        gr.initialize()
        self.assertTrue(gr.is_new_record())
        self.assertIsNone(gr.get_element('sys_id'))
        gr.sys_id = 'zzzz'
        # not considering nothing→something a change; only subsequent edits
        self.assertEqual(gr.get_element('sys_id').changes(), False)
        gr.sys_id = '1234'
        self.assertEqual(gr.get_element('sys_id').changes(), True)

    async def test_dotwalk_with_element(self):
        # build our own user -> department -> dept_head chain rather than relying on demo data;
        # fixtures are created with the sync client since only the reads are under test
        fx_client = ServiceNowClient(self.c.server, self.c.credentials)
        self.addCleanup(fx_client.session.close)
        head_email = f"{unique('pysnc_head')}@example.com"
        user_email = f"{unique('pysnc_user')}@example.com"
        dept_name = unique('pysnc_dept')
        with ExitStack() as fixtures:
            head = fixtures.enter_context(TempTestRecord(fx_client, 'sys_user', {
                'user_name': unique('pysnc_head'), 'email': head_email}))
            dept = fixtures.enter_context(TempTestRecord(fx_client, 'cmn_department', {
                'name': dept_name, 'dept_head': head.sys_id}))
            user = fixtures.enter_context(TempTestRecord(fx_client, 'sys_user', {
                'user_name': unique('pysnc_user'), 'email': user_email, 'department': dept.sys_id}))
            for fixture in (head, dept, user):
                self.assertTrue(fixture.sys_id, 'failed to create fixture record')

            gr = await self.client.GlideRecord('sys_user')
            gr.fields = 'sys_id,active,email,department,department.name,department.dept_head,department.dept_head.email'
            self.assertTrue(await gr.get(user.sys_id))
            print(gr.serialize(display_value='both'))

            self.assertEqual(gr.email, user_email)
            self.assertEqual(gr.department, dept.sys_id)
            self.assertEqual(gr.department.name, dept_name)

            self.assertEqual(gr.department.dept_head, head.sys_id)
            self.assertEqual(type(gr.department.dept_head), GlideElement)
            self.assertEqual(gr.department.dept_head.get_value(), head.sys_id)
            self.assertFalse(gr.department.dept_head.nil())

            self.assertEqual(gr.department.dept_head.email, head_email)
            self.assertEqual(type(gr.department.dept_head.email), GlideElement)

            self.assertRaisesRegex(
                AttributeError,
                r'.+has no attribute.+nor GlideElement.+',
                lambda: gr.department.description
            )
