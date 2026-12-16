from django.test import TestCase

# Create your tests here.

import requests

from unittest.mock import patch

from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import Autor, Livro


class BibliotecaApiTests(APITestCase):
    def setUp(self):
        self.usuario = User.objects.create_user(
            username="usuario_teste",
            password="senha_segura_123",
        )

        self.autor = Autor.objects.create(
            nome="Machado de Assis",
            nacionalidade="Brasileira",
        )

        self.livro = Livro.objects.create(
            titulo="Dom Casmurro",
            ano_publicacao=1899,
            autor=self.autor,
        )

    def test_obter_token_jwt(self):
        resposta = self.client.post(
            reverse("token_obtain_pair"),
            {
                "username": "usuario_teste",
                "password": "senha_segura_123",
            },
            format="json",
        )

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertIn("access", resposta.data)
        self.assertIn("refresh", resposta.data)

    def test_api_exige_autenticacao(self):
        resposta = self.client.get(reverse("livro-list"))

        self.assertEqual(
            resposta.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

    def test_usuario_autenticado_lista_livros(self):
        self.client.force_authenticate(user=self.usuario)

        resposta = self.client.get(reverse("livro-list"))

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(resposta.data["count"], 1)
        self.assertEqual(
            resposta.data["results"][0]["titulo"],
            "Dom Casmurro",
        )

    def test_usuario_autenticado_cria_livro(self):
        self.client.force_authenticate(user=self.usuario)

        resposta = self.client.post(
            reverse("livro-list"),
            {
                "titulo": "Memórias Póstumas de Brás Cubas",
                "ano_publicacao": 1881,
                "autor": self.autor.id,
            },
            format="json",
        )

        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Livro.objects.count(), 2)

    def test_api_filtra_livros_por_titulo(self):
        self.client.force_authenticate(user=self.usuario)

        resposta = self.client.get(
            reverse("livro-list"),
            {"search": "Casmurro"},
        )

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(resposta.data["count"], 1)
        self.assertEqual(
            resposta.data["results"][0]["titulo"],
            "Dom Casmurro",
        )

    def test_importa_livro_externo_para_catalogo(self):
        resposta = self.client.post(
            reverse("importar_livro_externo"),
            {
                "titulo": "Quincas Borba",
                "ano_publicacao": 1891,
                "nome_autor": "Machado de Assis",
            },
        )

        self.assertRedirects(resposta, reverse("lista_livros"))
        self.assertTrue(
            Livro.objects.filter(
                titulo="Quincas Borba",
                autor=self.autor,
            ).exists()
        )

    @patch("biblioteca.views.requests.get")
    def test_busca_externa_trata_timeout(self, mock_get):
        mock_get.side_effect = requests.exceptions.Timeout()

        resposta = self.client.get(
            reverse("buscar_livros_externos"),
            {"q": "Django"},
        )

        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertContains(
            resposta,
            "A consulta demorou muito para responder",
        )


class DownloadPublicDomainTests(TestCase):
    def setUp(self):
        self.autor = Autor.objects.create(
            nome="Machado de Assis",
            nacionalidade="Brasileira",
        )
        self.livro = Livro.objects.create(
            titulo="Dom Casmurro",
            ano_publicacao=1899,
            autor=self.autor,
        )

    @patch("biblioteca.services.requests.get")
    def test_encontra_edicao_publica_com_titulo_e_autor_correspondentes(self, mock_get):
        mock_get.return_value.json.return_value = {
            "results": [
                {
                    "title": "Dom Casmurro",
                    "copyright": False,
                    "authors": [{"name": "Assis, Machado de", "death_year": 1908}],
                    "translators": [],
                    "formats": {
                        "application/epub+zip": (
                            "https://www.gutenberg.org/ebooks/55752.epub3.images"
                        ),
                    },
                }
            ]
        }
        mock_get.return_value.raise_for_status.return_value = None

        from .services import obter_url_download

        url = obter_url_download(self.livro)

        self.assertEqual(
            url,
            "https://www.gutenberg.org/ebooks/55752.epub3.images",
        )
        mock_get.assert_called_once()

    @patch("biblioteca.services.requests.get")
    def test_nao_disponibiliza_livro_com_direitos_autorais(self, mock_get):
        mock_get.return_value.json.return_value = {
            "results": [
                {
                    "title": "Dom Casmurro",
                    "copyright": True,
                    "authors": [{"name": "Machado de Assis", "death_year": 1908}],
                    "translators": [],
                    "formats": {
                        "application/epub+zip": (
                            "https://www.gutenberg.org/ebooks/55752.epub3.images"
                        ),
                    },
                }
            ]
        }
        mock_get.return_value.raise_for_status.return_value = None

        from .services import obter_url_download

        self.assertIsNone(obter_url_download(self.livro))

    @patch("biblioteca.services.requests.get")
    def test_nao_disponibiliza_resultado_com_titulo_diferente(self, mock_get):
        mock_get.return_value.json.return_value = {
            "results": [
                {
                    "title": "Memórias Póstumas de Brás Cubas",
                    "copyright": False,
                    "authors": [{"name": "Machado de Assis", "death_year": 1908}],
                    "translators": [],
                    "formats": {
                        "application/epub+zip": (
                            "https://www.gutenberg.org/ebooks/54829.epub3.images"
                        ),
                    },
                }
            ]
        }
        mock_get.return_value.raise_for_status.return_value = None

        from .services import obter_url_download

        self.assertIsNone(obter_url_download(self.livro))

    @patch("biblioteca.views.obter_url_download")
    def test_rota_de_download_redireciona_para_arquivo_validado(self, mock_download):
        url = "https://www.gutenberg.org/ebooks/55752.epub3.images"
        mock_download.return_value = url

        resposta = self.client.get(
            reverse("baixar_livro", args=[self.livro.pk])
        )

        self.assertRedirects(
            resposta,
            url,
            fetch_redirect_response=False,
        )

    @patch("biblioteca.views.obter_url_download")
    def test_rota_informa_quando_nao_ha_edicao_elegivel(self, mock_download):
        mock_download.return_value = None

        resposta = self.client.get(
            reverse("baixar_livro", args=[self.livro.pk]),
            follow=True,
        )

        self.assertContains(
            resposta,
            "Não encontramos uma edição que atenda aos critérios",
        )

    @patch("biblioteca.services.requests.get")
    def test_encontra_url_html_para_visualizacao_online(self, mock_get):
        mock_get.return_value.json.return_value = {
            "results": [
                {
                    "title": "Dom Casmurro",
                    "copyright": False,
                    "authors": [{"name": "Assis, Machado de", "death_year": 1908}],
                    "translators": [],
                    "formats": {
                        "text/html": "https://www.gutenberg.org/files/55752/55752-h/55752-h.htm",
                        "application/epub+zip": "https://www.gutenberg.org/ebooks/55752.epub3.images",
                    },
                }
            ]
        }
        mock_get.return_value.raise_for_status.return_value = None

        from .services import obter_urls_edicao

        edicao = obter_urls_edicao(self.livro)

        self.assertEqual(
            edicao["visualizacao"],
            "https://www.gutenberg.org/files/55752/55752-h/55752-h.htm",
        )
        self.assertEqual(
            edicao["download"],
            "https://www.gutenberg.org/ebooks/55752.epub3.images",
        )

    @patch("biblioteca.views.obter_urls_edicao")
    def test_rota_de_visualizacao_redireciona_para_html_validado(self, mock_edicao):
        url = "https://www.gutenberg.org/files/55752/55752-h/55752-h.htm"
        mock_edicao.return_value = {"visualizacao": url, "download": None}

        resposta = self.client.get(
            reverse("visualizar_livro", args=[self.livro.pk])
        )

        self.assertRedirects(
            resposta,
            url,
            fetch_redirect_response=False,
        )

    @patch("biblioteca.views.obter_urls_edicao")
    def test_visualizacao_informa_quando_html_nao_existe(self, mock_edicao):
        mock_edicao.return_value = {"visualizacao": None, "download": "https://www.gutenberg.org/ebooks/55752.epub3.images"}

        resposta = self.client.get(
            reverse("visualizar_livro", args=[self.livro.pk]),
            follow=True,
        )

        self.assertContains(resposta, "Esta edição não possui leitura online em HTML.")
