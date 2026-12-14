class ServiceError(Exception):
    """Error que el cliente puede entender y corregir."""

    status = 400

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class InvalidInput(ServiceError):
    """El archivo o los parámetros no se pueden leer."""


class Infeasible(ServiceError):
    """La entrada es válida, pero ningún portafolio cumple las restricciones."""

    status = 422
