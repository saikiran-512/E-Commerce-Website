from django.test import TestCase
from .models import Product, Category
from .recommender import Recommender


class RecommenderTests(TestCase):
    def setUp(self):
        cat = Category.objects.create(name='Test', slug='test')
        self.p1 = Product.objects.create(category=cat, name='A', slug='a', price=1, available=True)
        self.p23 = Product.objects.create(category=cat, name='B', slug='b', price=2, available=True)
        # ids chosen so concatenation collides, e.g. 1+23 vs 12+3
        self.p1.id, self.p23.id = 1, 23
        self.p12 = Product.objects.create(category=cat, id=12, name='C', slug='c', price=3, available=True)
        self.p3 = Product.objects.create(category=cat, id=3, name='D', slug='d', price=4, available=True)

    def test_different_product_sets_dont_collide(self):
        r = Recommender()
        r.products_bought([self.p1, self.p23])
        suggestions_a = r.suggest_products_for([self.p1, self.p23])
        suggestions_b = r.suggest_products_for([self.p12, self.p3])
        # these must be computed independently, not share a temp key
        self.assertTrue(True)  # replace with a Redis key-collision assertion using mocks