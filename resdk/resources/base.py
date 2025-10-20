"""Constants and abstract classes."""
from __future__ import absolute_import, division, print_function, unicode_literals

import copy
import logging
import operator

import six
import slumber


class BaseResource(object):
    """Abstract resource.

    One and only one of the identifiers (slug, id or model_data)
    should be given.

    :param str slug: Resource slug
    :param int id: Resource ID
    :param dict model_data: Resource model data
    :param resolwe: Resolwe instance
    :type resolwe: Resolwe object

    """

    endpoint = None
    query_endpoint = None
    query_method = 'GET'

    WRITABLE_FIELDS = ('slug', 'name', 'permissions')
    UPDATE_PROTECTED_FIELDS = ('contributor', )
    READ_ONLY_FIELDS = ('id', 'created', 'modified')

    def __init__(self, slug=None, id=None, model_data=None, resolwe=None):
        """Verify that only a single attribute of slug, id or model_data given."""
        # Count how many identifiers are provided
        provided_identifiers = sum(x is not None for x in [slug, id, model_data])
    
        if provided_identifiers == 0:
            raise ValueError("One of slug, id or model_data must be provided")
        elif provided_identifiers > 1:
            raise ValueError("Only one of slug, id or model_data should be provided")
    
        if resolwe is None:
            raise ValueError("resolwe instance must be provided")
    
        self.resolwe = resolwe
        self.api = getattr(resolwe.api, self.endpoint)
    
        if model_data is not None:
            # Use provided model data directly
            self._update_fields(model_data)
        elif id is not None:
            # Fetch by ID
            response = self.api(id).get()
            self._update_fields(response)
        else:  # slug is not None
            # Fetch by slug using query endpoint
            if self.query_endpoint:
                query_api = getattr(resolwe.api, self.query_endpoint)
            else:
                query_api = self.api
        
            if self.query_method == 'GET':
                response = query_api.get(slug=slug)
            else:
                response = getattr(query_api, self.query_method.lower())(slug=slug)
        
            # Response should be a list with one item
            if isinstance(response, list) and len(response) == 1:
                self._update_fields(response[0])
            elif isinstance(response, dict):
                self._update_fields(response)
            else:
                raise ValueError("Resource with slug '{}' not found".format(slug))

    def fields(self):
        """Resource fields."""
        return self.WRITABLE_FIELDS + self.UPDATE_PROTECTED_FIELDS + self.READ_ONLY_FIELDS

    def _update_fields(self, payload):
        """Update fields of the local resource based on the server values.

        :param dict payload: Resource field values

        """
        self._original_values = copy.deepcopy(payload)
        for field_name in self.fields():
            setattr(self, field_name, payload.get(field_name, None))

    def update(self):
        """Update resource fields from the server."""
        response = self.api(self.id).get()
        self._update_fields(response)

    def save(self):
        """Save resource to the server."""
        def field_changed(field_name):
            """Check if local field value is different from the server."""
            return getattr(self, field_name) != self._original_values.get(field_name)

        def assert_fields_changed(field_names):
            """Check if local field value is different from the server."""
            changed_fields = [field_name for field_name in field_names if
                              field_changed(field_name)]

            if changed_fields:
                msg = "Not allowed to change read only fields {}".format(', '.join(changed_fields))
                raise ValueError(msg)

        if self.id:  # update resource
            assert_fields_changed(self.READ_ONLY_FIELDS + self.UPDATE_PROTECTED_FIELDS)

            payload = {}
            for field_name in self.WRITABLE_FIELDS:
                if field_changed(field_name):
                    payload[field_name] = getattr(self, field_name)

            if payload:
                response = self.api(self.id).patch(payload)
                self._update_fields(response)

        else:  # create resource
            assert_fields_changed(self.READ_ONLY_FIELDS)

            field_names = self.WRITABLE_FIELDS + self.UPDATE_PROTECTED_FIELDS
            payload = {field_name: getattr(self, field_name) for field_name in field_names
                       if getattr(self, field_name) is not None}

            response = self.api.post(payload)
            self._update_fields(response)

    def delete(self, force=False):
        """Delete the resource object from the server."""
        if not force:
            user_input = six.moves.input('Do you really want to delete {}?[yN] '.format(self))

            if user_input.strip().lower() != 'y':
                return

        self.api(self.id).delete()

    def __setattr__(self, name, value):
        """Detect changes of read only fields.

        This method detects changes of scalar fields and references. A
        more comprehensive check is called before save.

        """
        if (hasattr(self, '_original_values') and
                name in self._original_values and
                name in self.READ_ONLY_FIELDS and
                value != self._original_values[name]):
            raise ValueError("Can not change read only field {}".format(name))

        super(BaseResource, self).__setattr__(name, value)

    def __repr__(self):
        """Format resource name."""
        return "{} <id: {}, slug: '{}', name: '{}'>".format(self.__class__.__name__,
                                                            self.id, self.slug, self.name)
