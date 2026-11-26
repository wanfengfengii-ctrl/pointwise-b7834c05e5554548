from festival_http import ApiError


def parse_level(value, status=400):
    if type(value) is not int:
        raise ApiError(status, 'invalid_integer_level')
    return value


def parse_bounds(value):
    if not isinstance(value, list) or len(value) != 2:
        raise ApiError(422, 'invalid_bounds')
    lower, upper = (parse_level(endpoint, 422) for endpoint in value)
    if lower > upper:
        raise ApiError(422, 'reversed_bounds')
    return lower, upper
