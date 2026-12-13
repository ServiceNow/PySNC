"""
Offline tests for queries that are long enough to be routed through the Batch API.

When the encoded query is longer than ~10000 characters, ``GlideRecord._do_query`` sends the
table GET through ``/api/now/v1/batch``. The inner response of a batched request is never checked
by ``_send``/``_validate_response`` (only the outer batch POST is), so error codes have to be
handled by ``_do_query`` itself. These tests mock the HTTP layer, so no instance is required.
"""
import base64
import json
from unittest import TestCase
from unittest.mock import patch

import requests

from pysnc import ServiceNowClient
from pysnc.exceptions import NotFoundException, RequestException, RoleException


def _batch_reply(status_code, body, unserviced=False):
    """Build a fake ``requests.Response`` for a batch POST, echoing the request ids it was sent."""

    def _post(url, json=None, **kwargs):
        reply = requests.Response()
        reply.status_code = 200
        rest_requests = json['rest_requests']
        serviced = [] if unserviced else [
            {
                'id': r['id'],
                'status_code': status_code,
                'headers': [{'name': 'X-Total-Count', 'value': '0'}],
                'body': base64.b64encode(_dumps(body)).decode(),
            }
            for r in rest_requests
        ]
        reply._content = _dumps({
            'batch_request_id': str(json['batch_request_id']),
            'serviced_requests': serviced,
            'unserviced_requests': [r['id'] for r in rest_requests] if unserviced else [],
        })
        return reply

    return _post


def _dumps(obj):
    return json.dumps(obj).encode()


ACL_ERROR = {'error': {'message': 'User Not Authorized', 'detail': 'Required to provide Auth information'}}


class TestBatchQueryErrors(TestCase):

    def setUp(self):
        self.client = ServiceNowClient('https://example.service-now.com', ('user', 'pass'))

    def tearDown(self):
        self.client.session.close()

    def _long_query_record(self):
        gr = self.client.GlideRecord('incident')
        # long enough to push the request onto the batch path
        gr.add_query('sys_id', 'IN', ','.join(f"{i:032x}" for i in range(400)))
        return gr

    def _run(self, post_side_effect, gr=None):
        gr = gr or self._long_query_record()
        with patch.object(self.client.session, 'post', side_effect=post_side_effect) as post:
            gr.query()
        return gr, post

    def test_batched_query_raises_role_exception_on_403(self):
        with self.assertRaises(RoleException):
            self._run(_batch_reply(403, ACL_ERROR))

    def test_batched_query_raises_not_found_on_404(self):
        with self.assertRaises(NotFoundException):
            self._run(_batch_reply(404, {'error': {'message': 'Invalid table incidentx'}}))

    def test_batched_query_raises_request_exception_on_500(self):
        with self.assertRaises(RequestException):
            self._run(_batch_reply(500, {'error': {'message': 'boom'}}))

    def test_batched_query_raises_when_never_serviced(self):
        with self.assertRaises(RequestException):
            self._run(_batch_reply(200, {}, unserviced=True))

    def test_unserviced_batch_gives_up_after_three_retries(self):
        # attempts 0, 1 and 2; giving up must not send a further (empty) batch
        gr = self._long_query_record()
        with patch.object(self.client.session, 'post', side_effect=_batch_reply(200, {}, unserviced=True)) as post:
            with self.assertRaises(RequestException):
                gr.query()
        self.assertEqual(post.call_count, 3)

    def test_batched_query_success_still_returns_rows(self):
        body = {'result': [{'sys_id': {'value': 'a' * 32, 'display_value': 'a' * 32}}]}

        def _post(url, json=None, **kwargs):
            reply = _batch_reply(200, body)(url, json=json)
            data = reply.json()
            data['serviced_requests'][0]['headers'] = [{'name': 'X-Total-Count', 'value': '1'}]
            reply._content = _dumps(data)
            return reply

        gr, _ = self._run(_post)
        self.assertEqual(len(gr), 1)
        self.assertTrue(gr.next())
        self.assertEqual(gr.sys_id, 'a' * 32)
