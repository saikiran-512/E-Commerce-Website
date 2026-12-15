from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from .recommender import Recommender


class RecommenderTests(TestCase):

    @patch('shop.recommender.r')
    def test_different_product_sets_dont_collide(self, redis_client):
        redis_client.zrange.return_value = []

        recommender = Recommender()

        recommender.suggest_products_for([
            SimpleNamespace(id=1),
            SimpleNamespace(id=23),
        ])

        recommender.suggest_products_for([
            SimpleNamespace(id=12),
            SimpleNamespace(id=3),
        ])

        temporary_keys = [
            call.args[0]
            for call in redis_client.zunionstore.call_args_list
        ]

        self.assertEqual(len(temporary_keys), 2)
        self.assertNotEqual(
            temporary_keys[0],
            temporary_keys[1],
        )
        self.assertEqual(redis_client.delete.call_count, 2)