import requests
from unittest.mock import MagicMock, patch

from backend.services.github_client import github_request


def test_retries_on_500_then_succeeds():
    responses = [MagicMock(status_code=500), MagicMock(status_code=200)]
    with patch('backend.services.github_client.requests.request', side_effect=responses) as request_mock, \
            patch('backend.services.github_client.time.sleep') as sleep_mock:
        response = github_request('GET', 'https://example.com')

    assert response.status_code == 200
    assert request_mock.call_count == 2
    sleep_mock.assert_called_once()


def test_retries_on_network_error():
    responses = [requests.ConnectionError('boom'), MagicMock(status_code=200)]
    with patch('backend.services.github_client.requests.request', side_effect=responses) as request_mock, \
            patch('backend.services.github_client.time.sleep'):
        response = github_request('GET', 'https://example.com')

    assert response.status_code == 200
    assert request_mock.call_count == 2


def test_gives_up_after_max_retries():
    with patch('backend.services.github_client.requests.request', side_effect=requests.ConnectionError('boom')) as request_mock, \
            patch('backend.services.github_client.time.sleep'):
        try:
            github_request('GET', 'https://example.com')
        except requests.ConnectionError:
            pass
        else:
            raise AssertionError('expected ConnectionError')

    assert request_mock.call_count == 4


def test_no_retry_on_404():
    response = MagicMock(status_code=404)
    with patch('backend.services.github_client.requests.request', return_value=response) as request_mock, \
            patch('backend.services.github_client.time.sleep') as sleep_mock:
        result = github_request('GET', 'https://example.com')

    assert result.status_code == 404
    assert request_mock.call_count == 1
    sleep_mock.assert_not_called()


def test_honors_retry_after():
    first = MagicMock(status_code=429)
    first.headers = {'Retry-After': '2'}
    second = MagicMock(status_code=200)
    with patch('backend.services.github_client.requests.request', side_effect=[first, second]), \
            patch('backend.services.github_client.time.sleep') as sleep_mock:
        result = github_request('GET', 'https://example.com')

    assert result.status_code == 200
    sleep_mock.assert_called_once_with(2)
