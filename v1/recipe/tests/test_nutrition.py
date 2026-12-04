#!/usr/bin/env python
# encoding: utf-8

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from rest_framework.test import APIClient

from v1.recipe.models import Recipe


class RecipeNutritionTests(TestCase):
    """ Optional per serving nutrition values and the calculated net carbs """
    fixtures = [
        'test/users.json',
        'course_data.json',
        'cuisine_data.json',
        'ing_data.json',
        'recipe_data.json'
    ]
    list_url = '/api/v1/recipe/recipes/'
    url = '/api/v1/recipe/recipes/tasty-chili/'

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=Recipe.objects.get(slug='tasty-chili').author)

    def new_recipe(self, **extra):
        data = {
            'title': 'Nutritious', 'directions': 'Cook.', 'servings': 4, 'prep_time': 1, 'cook_time': 1,
            'cuisine': {'id': 1}, 'course': {'id': 2},
            'ingredient_groups': [{'title': '', 'ingredients': []}],
        }
        data.update(extra)
        return self.client.post(self.list_url, data, format='json')

    def patch(self, **data):
        return self.client.patch(self.url, data, format='json')

    def assert_nutrition(self, data, calories, carbs, fiber, net_carbs):
        self.assertEqual(
            [data[k] for k in ('calories', 'carbs', 'fiber', 'net_carbs')],
            [calories, carbs, fiber, net_carbs]
        )

    def test_existing_recipes_have_no_values(self):
        self.assert_nutrition(self.client.get(self.url).json(), None, None, None, None)

    def test_create_without_values(self):
        resp = self.new_recipe()
        self.assertEqual(resp.status_code, 200)
        self.assert_nutrition(resp.json(), None, None, None, None)

    def test_create_with_values(self):
        resp = self.new_recipe(calories='350', carbs='30.3', fiber=10.1)
        self.assertEqual(resp.status_code, 200)
        self.assert_nutrition(resp.json(), 350, 30.3, 10.1, 20.2)
        saved = self.client.get(self.list_url + resp.json()['slug'] + '/').json()
        self.assert_nutrition(saved, 350, 30.3, 10.1, 20.2)

    def test_zero_is_a_value(self):
        resp = self.new_recipe(calories=0, carbs=0, fiber=0)
        self.assert_nutrition(resp.json(), 0, 0, 0, 0)

    def test_net_carbs_needs_both_carbs_and_fiber(self):
        self.assert_nutrition(self.patch(carbs=12).json(), None, 12, None, None)
        self.assert_nutrition(self.patch(carbs='', fiber=3).json(), None, None, 3, None)

    def test_net_carbs_cannot_be_entered_by_hand(self):
        resp = self.patch(carbs=20, fiber=5, net_carbs=99)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['net_carbs'], 15)

    def test_values_are_rounded_to_one_decimal(self):
        self.assert_nutrition(self.patch(carbs='10.25', fiber='1.04').json(), None, 10.3, 1, 9.3)

    def test_partial_update_keeps_other_values_and_blank_clears(self):
        self.patch(calories=200, carbs=20, fiber=5)
        self.assert_nutrition(self.patch(title='Renamed').json(), 200, 20, 5, 15)
        self.assert_nutrition(self.patch(calories='', carbs=None, fiber='').json(), None, None, None, None)

    def test_invalid_values_are_rejected(self):
        for key, value in (
                ('calories', -1), ('calories', 1.5), ('calories', 'lots'), ('calories', 10 ** 12),
                ('carbs', -0.1), ('carbs', 'NaN'), ('carbs', 'Infinity'), ('carbs', 100000),
                ('fiber', True), ('fiber', [1])):
            resp = self.patch(**{key: value})
            self.assertEqual(resp.status_code, 400, (key, value))
            self.assertIn(key, resp.json())
        self.assert_nutrition(self.client.get(self.url).json(), None, None, None, None)

    def test_fiber_cannot_exceed_carbs(self):
        count = Recipe.objects.count()
        self.assertEqual(self.new_recipe(carbs=5, fiber=6).status_code, 400)
        self.assertEqual(Recipe.objects.count(), count)

        self.patch(carbs=10, fiber=4)
        # Only one of the two is sent; it is checked against the saved value.
        self.assertEqual(self.patch(fiber=11).status_code, 400)
        self.assertEqual(self.patch(carbs=3).status_code, 400)
        self.assert_nutrition(self.client.get(self.url).json(), None, 10, 4, 6)

    def test_rejected_update_changes_nothing(self):
        before = self.client.get(self.url).json()
        resp = self.patch(carbs=1, fiber=2, title='Changed', tags=[{'title': 'new'}],
                          ingredient_groups=[{'title': 'x', 'ingredients': []}])
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self.client.get(self.url).json(), before)

    def test_model_validation_used_by_admin(self):
        recipe = Recipe.objects.get(slug='tasty-chili')
        recipe.carbs, recipe.fiber = Decimal('1'), Decimal('2')
        with self.assertRaises(ValidationError):
            recipe.full_clean()
        recipe.carbs, recipe.fiber = Decimal('-1'), None
        with self.assertRaises(ValidationError):
            recipe.full_clean()
