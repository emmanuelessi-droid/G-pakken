from marshmallow import Schema, fields, validate, ValidationError

class AdmissionSchema(Schema):
    full_name = fields.String(required=True)
    birth_date = fields.String()
    class_name = fields.String()
    parent_name = fields.String()
    phone = fields.String()
    email = fields.Email()

