"""Template tag para versionar los archivos estaticos.

Django no envia cabeceras Cache-Control ni ETag en desarrollo, por lo que
los navegadores aplican cache heuristico y sirven versiones antiguas del CSS
y JS. Anadiendo el mtime del archivo como parametro de query, cada cambio
genera una URL nueva y el navegador descarga la version actualizada.
"""

import os

from django import template
from django.conf import settings
from django.templatetags.static import static

register = template.Library()


@register.simple_tag
def static_versioned(path):
    """Devuelve la URL de un archivo estatico con un parametro de version.

    La version es el timestamp de modificacion del archivo, de modo que
    cambia solo cuando el archivo cambia.
    """
    url = static(path)

    # Buscar el archivo en los directorios de static
    relative_path = path
    for static_dir in getattr(settings, "STATICFILES_DIRS", []):
        candidate = os.path.join(static_dir, relative_path)
        if os.path.isfile(candidate):
            version = int(os.path.getmtime(candidate))
            return "%s?v=%d" % (url, version)

    # Si no se encuentra (p.ej. archivos de apps), se devuelve la URL normal
    return url
