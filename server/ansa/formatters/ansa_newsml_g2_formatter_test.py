import io
import settings
import superdesk

from datetime import datetime, timezone
from lxml import etree
from unittest import mock
from unittest import TestCase as UnitTestCase
from urllib.parse import urlparse
from eve.versioning import insert_versioning_documents

from superdesk.utc import utcnow
from superdesk.tests import TestCase
from .ansa_newsml_g2_formatter import ANSAPlainTextNewsMLG2Formatter, ANSAHTMLNewsMLG2Formatter

geoname = {
    "state_code": "16",
    "region_code": "FI",
    "state": "Toscana",
    "code": "3176959",
    "name": "Firenze",
    "tz": "Europe/Rome",
    "scheme": "geonames",
    "country": "Italia",
    "feature_class": "P",
    "region": "Firenze",
    "continent_code": "EU",
    "location": {"lat": 43.77925, "lon": 11.24626},
    "country_code": "IT",
}


def ns(value):
    return "{http://iptc.org/std/nar/2006-10-01/}%s" % value


def get_content_meta(xml):
    return xml.find("/".join([ns("itemSet"), ns("newsItem"), ns("contentMeta")]))


class ANSANewsmlG2ExtraFormatterTestCase(UnitTestCase):
    def test_actual_picture_extra_payload(self):
        extra = {
            "city": "Paris",
            "nation": "France",
            "coauthor": ["STF", "STF"],
            "supplier": "AFP",
            "DateCreated": datetime(2026, 10, 6, 9, 56, 1, tzinfo=timezone.utc),
            "DateRelease": datetime(2026, 10, 7, 5, 22, 26, tzinfo=timezone.utc),
        }
        for formatter_class in (ANSAPlainTextNewsMLG2Formatter, ANSAHTMLNewsMLG2Formatter):
            with self.subTest(formatter=formatter_class.name):
                content_meta = etree.Element("contentMeta")

                formatter_class()._format_extra({"extra": extra}, content_meta)

                contributors = content_meta.findall("contributor")
                self.assertEqual(["STF", "AFP"], [elem.find("name").text for elem in contributors])
                self.assertEqual(
                    ["ctrol:coAuthor", "ctrol:supplier"],
                    [elem.get("role") for elem in contributors],
                )

    def test_empty_contributor(self):
        for field in ("digitator", "coauthor", "supplier"):
            for value in (None, "", " \t\n ", b"", b" \t\n ", []):
                with self.subTest(field=field, value=value):
                    content_meta = etree.Element("contentMeta")

                    ANSAPlainTextNewsMLG2Formatter()._format_extra({"extra": {field: value}}, content_meta)

                    self.assertEqual([], content_meta.findall("contributor"))

    def test_same_name_in_different_roles(self):
        content_meta = etree.Element("contentMeta")
        extra = {"coauthor": ["AFP", "AFP"], "supplier": "AFP"}

        ANSAPlainTextNewsMLG2Formatter()._format_extra({"extra": extra}, content_meta)

        contributors = content_meta.findall("contributor")
        self.assertEqual(["AFP", "AFP"], [elem.find("name").text for elem in contributors])
        self.assertEqual(["ctrol:coAuthor", "ctrol:supplier"], [elem.get("role") for elem in contributors])

    def test_scalar_contributor(self):
        extra = {"city": "Paris", "coauthor": None, "nation": "France", "supplier": "AFP"}
        content_meta = etree.Element("contentMeta")

        ANSAPlainTextNewsMLG2Formatter()._format_extra({"extra": extra}, content_meta)

        contributors = content_meta.findall("contributor")
        self.assertEqual(1, len(contributors))
        self.assertEqual("ctrol:supplier", contributors[0].get("role"))
        self.assertEqual("AFP", contributors[0].find("name").text)

    def test_list_contributor(self):
        for field, role in (
            ("digitator", "descrWriter"),
            ("coauthor", "coAuthor"),
            ("supplier", "supplier"),
        ):
            for formatter_class in (ANSAPlainTextNewsMLG2Formatter, ANSAHTMLNewsMLG2Formatter):
                for names, expected_names in (
                    (["AFP"], ["AFP"]),
                    (["AFP", "ANSA"], ["AFP", "ANSA"]),
                    (["AFP", "ANSA", "AFP", "ANSA"], ["AFP", "ANSA"]),
                    ([None, "", "AFP"], ["AFP"]),
                    ([None, "", " \t\n ", " STF ", "STF", " AFP "], ["STF", "AFP"]),
                    ([None, "", " \t\n "], []),
                    ([], []),
                ):
                    with self.subTest(field=field, formatter=formatter_class.name, names=names):
                        content_meta = etree.Element("contentMeta")

                        formatter_class()._format_extra({"extra": {field: names}}, content_meta)

                        contributors = content_meta.findall("contributor")
                        self.assertEqual(expected_names, [elem.find("name").text for elem in contributors])
                        self.assertEqual(
                            ["ctrol:{}".format(role)] * len(expected_names),
                            [elem.get("role") for elem in contributors],
                        )


@mock.patch("superdesk.publish.formatters.newsml_g2_formatter.generate_sequence_number", mock.AsyncMock(return_value=1))
class ANSANewsmlG2FormatterTestCase(TestCase):
    formatter = ANSAHTMLNewsMLG2Formatter()

    article = {
        "_id": "tag:aap.com.au:20150613:12345",
        "guid": "tag:aap.com.au:20150613:12345",
        "_current_version": 1,
        "anpa_category": [{"qcode": "a", "name": "Australian General News"}],
        "language": "en",
        "source": "AAP",
        "headline": "This is a test headline",
        "byline": "joe",
        "slugline": "slugline",
        "subject": [
            {"qcode": "02011001", "name": "international court or tribunal"},
            {"qcode": "02011002", "name": "extradition"},
            {"qcode": "020002007289230000", "name": "PHOTOMED", "output_code": "TECN", "scheme": "products"},
        ],
        "anpa_take_key": "take_key",
        "unique_id": "1",
        "body_html": "<p>The story body <b>HTML</b></p>\n<p>another paragraph</p><style></style>",
        "type": "text",
        "word_count": "1",
        "priority": "1",
        "state": "published",
        "urgency": 2,
        "pubstatus": "usable",
        "dateline": {
            "source": "ANSA",
            "text": "Roma (foo), Aug 01 ANSA -",
            "date": "2018-08-01T09:25:19+0000",
            "located": {
                "alt_name": "",
                "state": "Latium",
                "city_code": "Rome",
                "city": "Roma",
                "dateline": "city",
                "country_code": "IT",
                "country": "Italy",
                "tz": "Europe/Rome",
                "state_code": "IT.07",
            },
        },
        "creditline": "sample creditline",
        "copyrightholder": "FOO",
        "copyrightnotice": "FOO 2018",
        "keywords": ["traffic", "sport"],
        "abstract": "sample abstract",
        "place": [
            {
                "qcode": "Australia",
                "name": "Australia",
                "state": "",
                "country": "Australia",
                "world_region": "Oceania",
            },
            {
                "name": "Roma",
                "qcode": "n:Roma",
            },
        ],
        "company_codes": [{"name": "YANCOAL AUSTRALIA LIMITED", "qcode": "YAL", "security_exchange": "ASX"}],
        "sign_off": "Foo",
        "extra": {
            "subtitle": "<p>Subtitle text</p>",
            "shorttitle": "<p>Short headline</p>",
            "HeadingNews": "(ANSA)",
            "city": "Napoli",
            "nation": "Italia",
            "digitator": "Digi",
            "coauthor": "Coa",
            "supplier": "Sup",
        },
        "sms_message": "SMS message",
        "genre": [
            {
                "name": "Article (news)",
                "qcode": "Article",
            }
        ],
    }

    vocab = [
        {
            "_id": "rightsinfo",
            "items": [
                {
                    "name": "AAP",
                    "copyrightHolder": "copy right holder",
                    "copyrightNotice": "copy right notice",
                    "usageTerms": "terms",
                },
                {
                    "name": "default",
                    "copyrightHolder": "default copy right holder",
                    "copyrightNotice": "default copy right notice",
                    "usageTerms": "default terms",
                },
            ],
        }
    ]

    subscriber = {"_id": "foo", "name": "Foo", "config": {}, "destinations": []}

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.app.data.insert("vocabularies", self.vocab)
        self.app.config.update(
            {
                "LANGUAGES": settings.LANGUAGES,
            }
        )

    def get_article(self, updates=None):
        article = self.article.copy()
        article["firstcreated"] = article["versioncreated"] = utcnow()
        if updates:
            article.update(updates)
        return article

    async def test_html_content(self):
        article = self.get_article()
        formatter = ANSAHTMLNewsMLG2Formatter()
        _, doc = (await formatter.format(article, self.subscriber))[0]
        self.assertIn("<body>", doc)
        self.assertIn("<b>HTML</b>", doc)

    async def test_html_empty_content(self):
        article = self.get_article()
        article["body_html"] = ""
        formatter = ANSAHTMLNewsMLG2Formatter()
        _, doc = (await formatter.format(article, self.subscriber))[0]
        self.assertNotIn("<body>", doc)

    async def test_featured_item_link(self):
        media = self.app.media.put(io.BytesIO(b"test"))
        article = self.get_article()
        article["associations"] = {
            "featuremedia": {
                "type": "picture",
                "headline": "Head",
                "renditions": {
                    "original": {
                        "mimetype": "image/jpeg",
                        "media": media,
                    }
                },
            }
        }

        formatter = ANSAHTMLNewsMLG2Formatter()
        _, doc = (await formatter.format(article, self.subscriber))[0]
        self.assertIn("<link", doc)
        xml = etree.fromstring(doc.encode("utf-8"))
        link = xml.find(
            "/".join(
                [
                    ns("itemSet"),
                    ns("newsItem"),
                    ns("itemMeta"),
                    ns("link"),
                ]
            )
        )
        self.assertIsNotNone(link)
        self.assertEqual("image/jpeg", link.attrib["mimetype"])
        self.assertEqual("irel:seeAlso", link.attrib["rel"])
        self.assertIn("href", link.attrib)
        title = link.find(ns("title"))
        self.assertIsNotNone(title)
        self.assertEqual("Head", title.text)

    async def test_html_void(self):
        """Check that HTML void element use self closing tags, but other elements with no content use start/end pairs

        SDESK-947 regression test
        """
        article = self.get_article()
        article["body_html"] = (
            "<p><h1>The story body</h1><h3/>empty element on purpose<br/><strong>test</strong>"
            "<em/><br/>other test</p>"
        )
        formatter = ANSAHTMLNewsMLG2Formatter()
        _, doc = (await formatter.format(article, self.subscriber))[0]
        html_start = '<inlineXML contenttype="application/xhtml+xml">'
        html = doc[doc.find(html_start) + len(html_start) : doc.find("</inlineXML>")]
        self.assertIn("<html>", html)
        self.assertIn("<body>", html)
        self.assertIn("<h1>The story body</h1>", html)

    async def test_highlights(self):
        ids = self.app.data.insert(
            "highlights",
            [
                {"name": "Sports highlights"},
                {"name": "Finance highlights"},
            ],
        )

        article = self.get_article()
        article["highlights"] = ids
        seq, doc = (await self.formatter.format(article, {"name": "Test Subscriber"}))[0]
        xml = etree.fromstring(doc.encode("utf-8"))
        content_meta = get_content_meta(xml)
        subjects = content_meta.findall('{http://iptc.org/std/nar/2006-10-01/}subject[@type="highlight"]')
        self.assertEqual(2, len(subjects))
        self.assertEqual(subjects[0].attrib.get("id"), str(ids[0]))
        name = subjects[0].find(ns("name"))
        self.assertEqual("Sports highlights", name.text)

    async def test_gallery(self):
        article = self.get_article()
        article["body_html"] = "<p>body</p>"
        article["associations"] = {
            "gallery--1": {
                "type": "picture",
                "headline": "foo",
                "renditions": {
                    "original": {
                        "media": "picture1",
                        "width": 300,
                        "height": 200,
                    }
                },
            },
            "gallery--2": {
                "type": "picture",
                "headline": "bar",
                "renditions": {
                    "original": {
                        "media": "picture2",
                    }
                },
            },
            "canceled": None,
        }

        xml = await self.format(article)
        inline_xmls = xml.findall(".//%s" % ns("inlineXML"))
        self.assertEqual(2, len(inline_xmls))
        gallery = inline_xmls[1]
        self.assertEqual("gallery", gallery.get("rendition"))
        figures = gallery.findall(".//%s" % ns("figure"))
        self.assertEqual(2, len(figures))
        figure = figures[0]
        self.assertEqual(2, len(figure))
        img = figure[0]
        figcaption = figure[1]
        self.assertIn("src", img.attrib)
        self.assertTrue("foo", figcaption.text)

    async def format(self, article):
        formatter = ANSAHTMLNewsMLG2Formatter()
        _, doc = (await formatter.format(article, self.subscriber))[0]
        return etree.fromstring(doc.encode("utf-8"))

    async def test_sign_off(self):
        content_meta = await self.format_content_meta()
        creators = content_meta.findall(ns("creator"))
        self.assertEqual(1, len(creators))
        self.assertEqual("FOO", creators[0].get("literal"))

        content_meta = await self.format_content_meta({"sign_off": "FOO/BAR/BAZ"})
        creators = content_meta.findall(ns("creator"))
        self.assertEqual(1, len(creators))
        self.assertEqual("FOO-BAZ", creators[0].get("literal"))

        content_meta = await self.format_content_meta({"sign_off": "foo-bar"})
        creators = content_meta.findall(ns("creator"))
        self.assertEqual(1, len(creators))
        self.assertEqual("FOO-BAR", creators[0].get("literal"))

        content_meta = await self.format_content_meta({"sign_off": "a-b/c"})
        creators = content_meta.findall(ns("creator"))
        self.assertEqual(1, len(creators))
        self.assertEqual("A-B", creators[0].get("literal"))

        content_meta = await self.format_content_meta({"sign_off": "foo/"})
        creators = content_meta.findall(ns("creator"))
        self.assertEqual(1, len(creators))
        self.assertEqual("FOO", creators[0].get("literal"))

    def test_sign_off_xawes_ignores_empty_values(self):
        content_meta = etree.Element("contentMeta")
        article = {
            "sign_off": "zc/",
            "extra": {
                "Autore": "ZC",
                "Co-Autore": "",
                "Digitatore": "",
            },
        }

        self.formatter._format_sign_off_xawes(article, content_meta)

        creators = content_meta.findall("creator")
        self.assertEqual(1, len(creators))
        self.assertEqual("ZC", creators[0].get("literal"))

    async def test_headlines(self):
        content_meta = await self.format_content_meta()
        headlines = content_meta.findall(ns("headline"))
        self.assertEqual(4, len(headlines))
        self.assertIsNone(headlines[0].get("role"))
        self.assertEqual("This is a test headline", headlines[0].text)
        self.assertEqual("hld:subHeadline", headlines[1].get("role"))
        self.assertEqual("Subtitle text", headlines[1].text)
        self.assertEqual("hld:shortHeadline", headlines[2].get("role"))
        self.assertEqual("Short headline", headlines[2].text)
        self.assertEqual("hld:sms", headlines[3].get("role"))
        self.assertEqual("SMS message", headlines[3].text)

    async def test_headline_none(self):
        content_meta = await self.format_content_meta({"headline": None})
        headlines = content_meta.findall(ns("headline"))
        self.assertEqual(4, len(headlines))
        self.assertIsNone(headlines[0].get("role"))
        self.assertEqual("", headlines[0].text or "")

    def test_headline_formatting(self):
        cases = [
            ({}, ""),
            ({"headline": None}, ""),
            ({"headline": "", "priority": 2}, ""),
            ({"headline": " \n\t "}, ""),
            ({"headline": "  Test headline  "}, "Test headline"),
            ({"headline": "  ++ Test headline  ", "priority": 2}, "++ Test headline ++"),
            ({"headline": "  +++ Test headline  ", "priority": 2}, "+++ Test headline"),
            ({"headline": "  ++ Test headline  ", "priority": 4}, "++ Test headline"),
        ]
        for formatter in (ANSAPlainTextNewsMLG2Formatter(), ANSAHTMLNewsMLG2Formatter()):
            for article, expected in cases:
                with self.subTest(formatter=formatter.name, article=article):
                    content_meta = etree.Element("contentMeta")
                    formatter._format_headline(article, content_meta)
                    headlines = content_meta.findall("headline")
                    self.assertEqual(1, len(headlines))
                    self.assertEqual(expected, headlines[0].text)

    async def format_content_meta(self, updates=None):
        article = self.get_article(updates)
        xml = await self.format(article)
        return get_content_meta(xml)

    async def test_product_output_codes(self):
        content_meta = await self.format_content_meta()
        subject = content_meta.find(ns('subject[@qcode="products:020002007289230000"]'))
        self.assertIsNotNone(subject)
        self.assertEqual("PHOTOMED", subject.find(ns("name")).text)

    async def test_located(self):
        content_meta = await self.format_content_meta()
        located = content_meta.find(ns("located"))
        self.assertIsNotNone(located)
        self.assertEqual("city:ROME", located.get("qcode"))
        broader = located.findall(ns("broader"))
        self.assertEqual(2, len(broader))
        self.assertEqual("reg:Latium", broader[0].get("qcode"))
        self.assertEqual("cntry:ITALY", broader[1].get("qcode"))

    async def test_byline(self):
        content_meta = await self.format_content_meta()
        byline = content_meta.find(ns("by"))
        self.assertEqual("joe", byline.text)

    async def test_places(self):
        content_meta = await self.format_content_meta()
        places = content_meta.findall(ns('subject[@type="cpnat:geoArea"]'))
        self.assertEqual(1, len(places))
        self.assertEqual("n:Roma", places[0].get("qcode"))
        self.assertEqual("Roma", places[0].find(ns("name")).text)

    async def get_item(self, article_updates):
        article = self.get_article(article_updates)
        xml = await self.format(article)
        return xml.find(ns("itemSet/") + ns("newsItem"))

    async def test_use_original_ansa_id(self):
        updates = {"extra": {"ansaid": "tag:ansa:foo"}}
        item = await self.get_item(updates)
        self.assertEqual(updates["extra"]["ansaid"], item.get("guid"))

        updates["original_id"] = "some:other:id"
        item = await self.get_item(updates)
        self.assertNotEqual(updates["extra"]["ansaid"], item.get("guid"))

    async def test_semantics(self):
        updates = {
            "semantics": {
                "persons": ["Giorgio Ferrero", "Flavio"],
                "organizations": ["Biennale College", "College Cinema"],
            },
            "company_codes": [],
        }

        meta = await self.format_content_meta(updates)

        persons = meta.findall(ns('subject[@type="cpnat:person"]'))
        self.assertEqual(2, len(persons))
        self.assertEqual(updates["semantics"]["persons"][0], persons[0].find(ns("name")).text)
        self.assertEqual(updates["semantics"]["persons"][1], persons[1].find(ns("name")).text)

        orgs = meta.findall(ns('subject[@type="cpnat:organisation"]'))
        self.assertEqual(2, len(orgs))
        self.assertEqual(updates["semantics"]["organizations"][0], orgs[0].find(ns("name")).text)
        self.assertEqual(updates["semantics"]["organizations"][1], orgs[1].find(ns("name")).text)

    async def test_format_geonames_city(self):
        updates = {"place": [geoname]}
        meta = await self.format_content_meta(updates)

        places = meta.findall(ns('subject[@type="cptype:city"]'))
        self.assertEqual(1, len(places))

        place = places[0]
        self.assertEqual("geo:%s" % geoname["code"], place.get("qcode"))
        self.assertEqual(geoname["name"], place.find(ns("name")).text)

        continent = place.find(ns('broader[@type="cptype:continentalcode"]'))
        self.assertIsNotNone(continent)
        self.assertEqual("geo:EU", continent.get("qcode"))

        country = place.find(ns('broader[@type="cptype:country"]'))
        self.assertIsNotNone(country)
        self.assertEqual("geo:IT", country.get("qcode"))
        self.assertEqual(geoname["country"], country.find(ns("name")).text)

        region = place.find(ns('broader[@type="cptype:region"]'))
        self.assertIsNotNone(region)
        self.assertEqual("geo:%s" % geoname["state_code"], region.get("qcode"))
        self.assertEqual(geoname["state"], region.find(ns("name")).text)

        state = place.find(ns('broader[@type="cptype:statprov"]'))
        self.assertIsNotNone(state)
        self.assertEqual("geo:%s" % geoname["region_code"], state.get("qcode"))
        self.assertEqual(geoname["region"], state.find(ns("name")).text)

        geo = place.find(ns("geoAreaDetails"))
        self.assertIsNone(geo)

    async def test_genre(self):
        meta = await self.format_content_meta({})
        genre = meta.find(ns("genre"))
        self.assertIsNotNone(genre)
        self.assertEqual("genre:Article", genre.get("qcode"))
        self.assertEqual("Article (news)", genre.find(ns("name")).text)

    async def test_located_semantics(self):
        updates = {"dateline": {"located": {"place": geoname}, "text": geoname["name"]}}
        meta = await self.format_content_meta(updates)
        located = meta.find(ns("located"))
        self.assertIsNotNone(located)
        self.assertEqual("geo:%s" % geoname["code"], located.get("qcode"))
        geo = located.find(ns("geoAreaDetails"))
        self.assertIsNotNone(geo)
        position = geo.find(ns("position"))
        self.assertIsNotNone(position)
        self.assertEqual(str(geoname["location"]["lat"]), position.get("latitude"))
        self.assertEqual(str(geoname["location"]["lon"]), position.get("longitude"))

    async def test_desk_in_output(self):
        desks = [{"name": "SPO - Sports"}, {"name": "FIN - Finance"}]
        await superdesk.get_resource_service("desks").create_async(desks)

        article = self.article.copy()
        article["_id"] = article["guid"]

        article["task"] = {"desk": desks[0]["_id"], "stage": desks[0]["incoming_stage"]}
        insert_versioning_documents("archive", article)

        article["task"] = {"desk": desks[0]["_id"], "stage": desks[1]["working_stage"]}
        insert_versioning_documents("archive", article)

        article["task"] = {"desk": desks[1]["_id"], "stage": desks[1]["incoming_stage"]}
        insert_versioning_documents("archive", article)

        article["task"] = {"desk": desks[1]["_id"], "stage": desks[1]["working_stage"]}
        insert_versioning_documents("archive", article)
        self.app.data.insert("archive", [article])

        item = await self.get_item(article)
        service = item.find(ns("itemMeta")).find(ns("service"))
        self.assertIsNotNone(service)
        self.assertEqual(desks[1]["name"], service.find(ns("name")).text)

        signal = item.find(ns("itemMeta")).find(ns('signal[@qcode="red-address:FIN"]'))
        self.assertIsNotNone(signal)
        self.assertEqual("desk: FIN - Finance: Working Stage", signal.find(ns("name")).text)

        signal = item.find(ns("itemMeta")).find(ns('signal[@qcode="red-orig:SPO"]'))
        self.assertIsNotNone(signal)

    @mock.patch("ansa.formatters.ansa_newsml_g2_formatter.format_datetime", lambda **kwargs: "DATE")
    async def test_dateline(self):
        datelines = {
            "it": "(ANSA) - Roma (foo), DATE -",
            "en": "(ANSA) - Roma (foo), DATE -",
            "de": "(ANSA) - Roma (foo), DATE -",
            "es": "(ANSA) - Roma (foo) DATE -",
            "pt": "Roma (foo), DATE (ANSA) -",
            "ar": "(ANSA) - DATE - Roma (foo) -",
        }

        for lang, expected in datelines.items():
            content_meta = await self.format_content_meta({"language": lang})
            dateline = content_meta.find(ns("dateline"))
            self.assertEqual(expected, dateline.text, lang)

    @mock.patch("ansa.formatters.ansa_newsml_g2_formatter.format_datetime", lambda **kwargs: "DATE")
    async def test_dateline_source_fallback(self):
        extra = {k: v for k, v in self.article["extra"].items() if k != "HeadingNews"}

        # empty HeadingNews falls through to article["source"]
        content_meta = await self.format_content_meta({"extra": {**extra, "HeadingNews": ""}, "source": "AAP"})
        self.assertEqual("AAP - Roma (foo), DATE -", content_meta.find(ns("dateline")).text)

        # missing HeadingNews and empty source falls through to "(ANSA)"
        content_meta = await self.format_content_meta({"extra": extra, "source": ""})
        self.assertEqual("(ANSA) - Roma (foo), DATE -", content_meta.find(ns("dateline")).text)

    async def test_source(self):
        item = await self.get_item(self.article)
        signal = item.find(ns("itemMeta")).find(ns('signal[@qcode="source:(ANSA)"]'))
        self.assertIsNotNone(signal)

        article = self.article.copy()
        article["extra"] = {"HeadingNews": "BAR"}
        item = await self.get_item(article)
        signal = item.find(ns("itemMeta")).find(ns('signal[@qcode="source:BAR"]'))
        self.assertIsNotNone(signal)

    async def test_rewrite_guid_version(self):
        article1 = self.article.copy()
        article2 = self.article.copy()
        article3 = self.article.copy()

        article2["rewrite_of"] = article1["_id"]
        article2["rewrite_sequence"] = 1
        article2["_id"] = article2["guid"] = "bar"

        article3["rewrite_of"] = article2["_id"]
        article3["rewrite_sequence"] = 2
        article3["_id"] = article3["guid"] = "baz"

        self.app.data.insert("archive", [article1, article2, article3])

        item1 = await self.get_item(article1)
        self.assertEqual(article1["guid"], item1.get("guid"))
        self.assertEqual("1", item1.get("version"))

        item2 = await self.get_item(article2)
        self.assertEqual(article1["guid"], item2.get("guid"))
        self.assertEqual("2", item2.get("version"))

        item3 = await self.get_item(article3)
        self.assertEqual(article1["guid"], item3.get("guid"))
        self.assertEqual("3", item3.get("version"))

    async def test_empty_content(self):
        article = self.get_article()
        article.pop("body_html")
        formatter = ANSAHTMLNewsMLG2Formatter()
        _, doc = (await formatter.format(article, self.subscriber))[0]
        xml = etree.fromstring(doc.encode("utf-8"))
        html = xml.find(
            "/".join(
                [
                    ns("itemSet"),
                    ns("newsItem"),
                    ns("contentSet"),
                    ns("inlineXML"),
                ]
            )
        )
        self.assertIsNone(html)

    async def test_picture_content_meta(self):
        updates = {"type": "picture", "copyrightholder": "Foo", "alt_text": "Alt"}
        content_meta = await self.format_content_meta(updates)

        creditline = content_meta.find(ns("creditline"))
        self.assertEqual("Foo", creditline.text)

        genre = content_meta.find(ns("genre"))
        self.assertIsNone(genre)

        located = content_meta.find(ns("located"))
        self.assertIsNone(located)

        place = content_meta.find(ns('subject[@type="cptType:5"]'))
        self.assertIsNotNone(place)
        self.assertEqual("Napoli", place.get("literal"))
        self.assertEqual("Napoli", place.find(ns("name")).text)
        broader = place.find(ns("broader"))
        self.assertIsNotNone(broader)
        self.assertEqual("cptype:country", broader.get("type"))
        self.assertEqual("Italia", broader.find(ns("name")).text)

        self.assertEqual("Digi", content_meta.find(ns('contributor[@role="ctrol:descrWriter"]')).find(ns("name")).text)
        self.assertEqual("Coa", content_meta.find(ns('contributor[@role="ctrol:coAuthor"]')).find(ns("name")).text)
        self.assertEqual("Sup", content_meta.find(ns('contributor[@role="ctrol:supplier"]')).find(ns("name")).text)

        alt_text = content_meta.find(ns('description[@role="drol:altText"]'))
        self.assertIsNotNone(alt_text)

    async def test_picture_archive_photo(self):
        updates = {"type": "picture", "copyrightholder": None, "copyrightnotice": "ANSA", "alt_text": "Alt"}
        await self.format_content_meta(updates)

    async def test_right_info(self):
        item = await self.get_item({"type": "picture", "usageterms": "Foo usage"})
        rights_info = item.find(ns("rightsInfo"))
        self.assertIsNotNone(rights_info)
        copyrightholder = rights_info.find(ns("copyrightHolder"))
        self.assertEqual("FOO", copyrightholder.get("literal"))
        copyrightnotice = rights_info.find(ns("copyrightNotice"))
        self.assertEqual("FOO 2018", copyrightnotice.text)
        usageterms = rights_info.find(ns("usageTerms"))
        self.assertEqual("Foo usage", usageterms.text)

    async def test_keywords(self):
        content_meta = await self.format_content_meta()
        keywords = content_meta.findall(ns("keyword"))
        self.assertEqual(2, len(keywords))
        self.assertEqual("traffic", keywords[0].text)
        self.assertEqual("sport", keywords[1].text)

    async def test_plaintext_formatter(self):
        formatter = ANSAPlainTextNewsMLG2Formatter()
        article = self.get_article()
        _, doc = (await formatter.format(article, self.subscriber))[0]
        self.assertIn("<body>", doc)
        self.assertIn("<pre>The story body HTML\nanother paragraph</pre>", doc)
