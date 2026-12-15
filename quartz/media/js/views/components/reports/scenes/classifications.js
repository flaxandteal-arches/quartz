import _ from "underscore";
import ko from "knockout";
import arches from "arches";
import reportUtils from "utils/report";
import ClassificationsTemplate from "templates/views/components/reports/scenes/classifications.htm";
import "bindings/datatable";
import "bindings/reports";

export default ko.components.register(
    "views/components/reports/scenes/classifications",
    {
        viewModel: function (params) {
            const self = this;
            Object.assign(self, reportUtils);

            self.conPhasesTableConfig = {
                ...self.defaultTableConfig,
                columns: Array(16).fill(null),
            };

            self.aircraftConstructionConfig = {
                ...self.defaultTableConfig,
                columns: Array(19).fill(null),
            };

            self.maritimeProductionConfig = {
                ...self.defaultTableConfig,
                columns: Array(21).fill(null),
            };

            self.artefactProdTableConfiguration = {
                ...self.defaultTableConfig,
                columns: Array(14).fill(null),
            };

            self.componentsTableConfig = {
                ...self.defaultTableConfig,
                columns: Array(6).fill(null),
            };

            self.dimensionTableConfig = {
                ...self.defaultTableConfig,
                columns: Array(5).fill(null),
            };

            self.datesTableConfig = {
                ...self.defaultTableConfig,
                columns: Array(3).fill(null),
            };

            self.organizationFormationTableConfig = {
                ...self.defaultTableConfig,
                columns: Array(5).fill(null),
            };

            self.usePhasesTableConfig = {
                ...self.defaultTableConfig,
                columns: Array(10).fill(null),
            };

            self.stateThemeTableConfig = {
                ...self.defaultTableConfig,
                columns: Array(9).fill(null),
            };

            self.heritagePlaceMetatypeTableConfig = {
                ...self.defaultTableConfig,
                columns: Array(18).fill(null),
            };

            self.inscriptionsTableConfig = {
                ...self.defaultTableConfig,
                columns: Array(9).fill(null),
            };

            self.dataConfig = {
                production: undefined,
                artefactProduction: undefined,
                aircraftProduction: undefined,
                maritimeProduction: undefined,
                type: undefined,
                recordType: undefined,
                archaeologyStatus: undefined,
                importantSourceOfInformation: undefined,
                permissionToInterferePreviouslyGranted: undefined,
                deactivationReason: undefined,
                activityTimespan: undefined,
                components: undefined,
                usePhase: undefined,
                dimensions: undefined,
                inscriptions: undefined,
                dates: undefined,
                hlcPhase: undefined,
                organizationCurrency: undefined,
                organizationFormation: undefined,
                heritagePlaceMetatype: undefined,
            };

            self.cards = Object.assign({}, params.cards);
            self.resource = params?.data || undefined;
            self.edit = params.editTile || self.editTile;
            self.delete = params.deleteTile || self.deleteTile;
            self.add = params.addTile || self.addNewTile;
            self.components = ko.observableArray();
            self.production = ko.observableArray();
            self.dimensions = ko.observableArray();
            self.inscriptions = ko.observableArray();
            self.usePhases = ko.observableArray();
            self.typeData = ko.observable();
            self.recordTypeData = ko.observable();
            self.archaeologyStatusData = ko.observable();
            self.importantSourceOfInformationData = ko.observable();
            self.permissionToInterferePreviouslyGrantedData = ko.observable();
            self.deactivationReasonData = ko.observable();
            self.organizationFormation = ko.observableArray();
            self.dates = ko.observableArray();
            self.activityTimespan = ko.observable();
            self.heritagePlaceMetatypes = ko.observableArray();
            self.stateThemes = ko.observableArray();
            self.visible = {
                production: ko.observable(true),
                components: ko.observable(true),
                usePhase: ko.observable(true),
                dimensions: ko.observable(true),
                inscriptions: ko.observable(true),
                dates: ko.observable(true),
                organizationFormation: ko.observable(true),
                stateTheme: ko.observable(true),
                heritagePlaceMetatype: ko.observable(true),
            };
            Object.assign(self.dataConfig, params.dataConfig || {});

            if (!params?.compiled){
                if (self.dataConfig.type) {
                    const typeValue = self.getRawNodeValue(
                        params.data(),
                        self.dataConfig.type
                    );
                    self.typeData = ko.observable({
                        sections: [
                            {
                                title: "Type",
                                card: self.cards?.type,
                                data: [
                                    {
                                        key: "Type",
                                        value: Array.isArray(typeValue)
                                            ? typeValue
                                            : [typeValue],
                                        type: "kv",
                                    },
                                ],
                            },
                        ],
                    });
                }

                if (self.dataConfig.recordType) {
                    const recordTypeValue = self.getRawNodeValue(
                        params.data(),
                        self.dataConfig.recordType
                    );
                    self.recordTypeData = ko.pureComputed(() => ({
                        sections: [
                            {
                                title: "Record Type",
                                card: self.cards?.recordType,
                                data: self.usedEntries([
                                    {
                                        node: "record_type",
                                        key: "Record Type",
                                        value: Array.isArray(recordTypeValue)
                                            ? recordTypeValue
                                            : [recordTypeValue],
                                        type: "kv",
                                    },
                                ]),
                            },
                        ],
                    }));
                }

                if (self.dataConfig.archaeologyStatus) {
                    const archaeologyStatusValue = self.getRawNodeValue(
                        params.data(),
                        self.dataConfig.archaeologyStatus
                    );
                    self.archaeologyStatusData = ko.observable({
                        sections: [
                            {
                                title: "Archaeology Status",
                                card: self.cards?.archaeologyStatus,
                                data: [
                                    {
                                        key: "Archaeology Status",
                                        value: Array.isArray(archaeologyStatusValue)
                                            ? archaeologyStatusValue
                                            : [archaeologyStatusValue],
                                        type: "kv",
                                    },
                                ],
                            },
                        ],
                    });
                }

                if (self.dataConfig.importantSourceOfInformation) {
                    const importantSourceOfInformationValue = self.getRawNodeValue(
                        params.data(),
                        self.dataConfig.importantSourceOfInformation
                    );
                    self.importantSourceOfInformationData = ko.observable({
                        sections: [
                            {
                                title: "Important Source of Information",
                                card: self.cards?.importantSourceOfInformation,
                                data: [
                                    {
                                        key: "Important Source of Information",
                                        value: Array.isArray(importantSourceOfInformationValue)
                                            ? importantSourceOfInformationValue
                                            : [importantSourceOfInformationValue],
                                        type: "kv",
                                    },
                                ],
                            },
                        ],
                    });
                }

                if (self.dataConfig.permissionToInterferePreviouslyGranted) {
                    const permissionToInterferePreviouslyGrantedValue = self.getRawNodeValue(
                        params.data(),
                        self.dataConfig.permissionToInterferePreviouslyGranted
                    );
                    self.permissionToInterferePreviouslyGrantedData = ko.observable({
                        sections: [
                            {
                                title: "Permission to Interfere Previously Granted",
                                card: self.cards?.permissionToInterferePreviouslyGranted,
                                data: [
                                    {
                                        key: "Permission to Interfere Previously Granted",
                                        value: Array.isArray(permissionToInterferePreviouslyGrantedValue)
                                            ? permissionToInterferePreviouslyGrantedValue
                                            : [permissionToInterferePreviouslyGrantedValue],
                                        type: "kv",
                                    },
                                ],
                            },
                        ],
                    });
                }

                if (self.dataConfig.deactivationReason) {
                    const deactivationReasonValue = self.getRawNodeValue(
                        params.data(),
                        self.dataConfig.deactivationReason
                    );
                    self.deactivationReasonData = ko.observable({
                        sections: [
                            {
                                title: "Deactivation Reason",
                                card: self.cards?.deactivationReason,
                                data: [
                                    {
                                        key: "Deactivation Reason",
                                        value: Array.isArray(deactivationReasonValue)
                                            ? deactivationReasonValue
                                            : [deactivationReasonValue],
                                        type: "kv",
                                    },
                                ],
                            },
                        ],
                    });
                }

                if (self.dataConfig.activityTimespan) {
                    self.activityTimespan = ko.observable({
                        sections: [
                            {
                                title: "Activity Timespan",
                                card: self.cards?.activityTimespan,
                                data: [
                                    {
                                        key: "Display Date",
                                        value: self.getNodeValue(
                                            params.data(),
                                            self.dataConfig.activityTimespan,
                                            "Display Date"
                                        ),
                                        type: "kv",
                                    },
                                    {
                                        key: "Activity Start Date",
                                        value: self.getNodeValue(
                                            params.data(),
                                            self.dataConfig.activityTimespan,
                                            "Activity Start Date"
                                        ),
                                        type: "kv",
                                    },
                                    {
                                        key: "Activity End Date",
                                        value: self.getNodeValue(
                                            params.data(),
                                            self.dataConfig.activityTimespan,
                                            "Activity End Date"
                                        ),
                                        type: "kv",
                                    },
                                    {
                                        key: "Activity Date Qualifier",
                                        value: self.getNodeValue(
                                            params.data(),
                                            self.dataConfig.activityTimespan,
                                            "Activity Date Qualifier"
                                        ),
                                        type: "kv",
                                    },
                                ],
                            },
                        ],
                    });
                }

                const artefactProductionNode = self.getRawNodeValue(
                    params.data(),
                    self.dataConfig.artefactProduction
                );
                if (Array.isArray(artefactProductionNode)) {
                    self.production(
                        artefactProductionNode.map((node) => {
                            const material = self.getNodeValue(node, "material");
                            const productionTechnique = self.getNodeValue(node, "production technique");
                            const dateQualifier = self.getNodeValue(node, "production time span", "production time span date qualifier");
                            const endDate = self.getNodeValue(node, "production time span", "to date");
                            const interpretationConfidence = self.getNodeValue(node, "phase classification", "phase certainty");
                            const method = self.getNodeValue(node, "production method");
                            const period = self.getNodeValue(node, "cultural period");
                            const periodLink = self.getResourceLink(self.getRawNodeValue(node, "cultural period"));
                            const producer = self.getNodeValue(node, { testPaths: [["associated person"], ["producer"]] });
                            const producerLink = self.getResourceLink(self.getRawNodeValue(node, { testPaths: [["associated person"], ["producer"]] }));
                            const artefactType = self.getNodeValue(node, "phase classification", "artefact type");
                            const phaseCertainty = self.getNodeValue(node, "phase classification", "phase certainty");
                            const phaseDescription = self.getNodeValue(node, "phase classification", "phase classification description", "phase description");
                            const phaseDescriptionType = self.getNodeValue(node, "phase classification", "phase classification description", "phase description type");
                            const phaseEvidence = self.getNodeValue(node, "phase classification", "phase evidence type");
                            const startDate = self.getNodeValue(node, "production time span", "from date");
                            const tileid = self.getTileId(node);
                            return { artefactType, dateQualifier, endDate, interpretationConfidence, material, method, producer, producerLink, period, periodLink, phaseCertainty, phaseDescription, phaseDescriptionType, phaseEvidence, productionTechnique, startDate, tileid };
                        })
                    );
                }

                const constructionPhasesNode = self.getRawNodeValue(
                    params.data(),
                    self.dataConfig.production
                );
                if (Array.isArray(constructionPhasesNode)) {
                    self.production(
                        constructionPhasesNode.map((x) => {
                            const constructionMaterial = self.getNodeValue(x, { testPaths: [["main construction material"], ["material"]] });
                            const constructionTechnique = self.getNodeValue(x, { testPaths: [["construction technique"], ["production technique"]] });
                            const coveringMaterial = self.getNodeValue(x, "covering material");
                            const dateConfidence = self.getNodeValue(x, "construction phase timespan", "confidence of dating");
                            const dateQualifier = self.getNodeValue(x, "construction phase timespan", "construction phase date qualifier");
                            const displayDate = self.getNodeValue(x, "construction phase timespan", "construction phase display date");
                            const endDate = self.getNodeValue(x, "construction phase timespan", "construction phase end date");
                            const interpretationConfidence = self.getNodeValue(x, "phase classification", "phase certainty");
                            const method = self.getNodeValue(x, "construction method");
                            const period = self.getNodeValue(x, "cultural period");
                            const periodLink = self.getResourceLink(self.getRawNodeValue(x, "cultural period"));
                            const phase = self.getNodeValue(x, "construction phase type");
                            const phaseDescription = self.getNodeValue(x, "phase classification", "phase classification description", "phase description");
                            const phaseEvidence = self.getNodeValue(x, "phase classification", "construction phase evidence type");
                            const startDate = self.getNodeValue(x, "construction phase timespan", "construction phase start date");
                            const tileid = self.getTileId(x);
                            const assetType = self.getNodeValue(x, { testPaths: [["phase classification", "asset type"], ["phase classification", "monument type"], ["phase classification", "area type"], ["phase classification", "heritage item type"]] });
                            return { assetType, constructionMaterial, constructionTechnique, coveringMaterial, dateConfidence, dateQualifier, displayDate, endDate, interpretationConfidence, method, period, periodLink, phase, phaseDescription, phaseEvidence, startDate, tileid };
                        })
                    );
                }

                if (Array.isArray(constructionPhasesNode)) {
                    self.heritagePlaceMetatypes(
                        constructionPhasesNode
                            .map((x) => {
                                const heritageItemType = self.getNodeValue(x, "phase classification", "heritage item type");
                                const heritagePlaceMetatype = self.getNodeValue(x, "phase classification", "heritage item type", "heritage place metatype");
                                const style = self.getNodeValue(x, "style");
                                const historicalPeriod = self.getNodeValue(x, "historical period");
                                const culturalPeriod = self.getNodeValue(x, "cultural period");
                                const startDate = self.getNodeValue(x, "construction phase timespan", "construction phase start date");
                                const endDate = self.getNodeValue(x, "construction phase timespan", "construction phase end date");
                                const dateQualifier = self.getNodeValue(x, "construction phase timespan", "construction phase date qualifier");
                                const displayDate = self.getNodeValue(x, "construction phase timespan", "construction phase display date");
                                const dateConfidence = self.getNodeValue(x, "construction phase timespan", "confidence of dating");
                                const phaseDescription = self.getNodeValue(x, "phase classification", "phase classification description", "phase description");
                                const phaseEvidence = self.getNodeValue(x, "phase classification", "construction phase evidence type");
                                const interpretationConfidence = self.getNodeValue(x, "phase classification", "phase certainty");
                                const constructionMaterial = self.getNodeValue(x, "main construction material");
                                const coveringMaterial = self.getNodeValue(x, "covering material");
                                const method = self.getNodeValue(x, "construction method");
                                const constructionTechnique = self.getNodeValue(x, "construction technique");
                                const tileid = self.getTileId(x);
                                return { heritageItemType, heritagePlaceMetatype, style, historicalPeriod, culturalPeriod, startDate, endDate, dateQualifier, displayDate, dateConfidence, phaseDescription, phaseEvidence, interpretationConfidence, constructionMaterial, coveringMaterial, method, constructionTechnique, tileid };
                            })
                            .filter((entry) =>
                                Object.entries(entry).some(
                                    ([k, value]) => k !== "tileid" && value && value !== "--"
                                )
                            )
                    );
                }

                const aircraftProductionNode = self.getRawNodeValue(
                    params.data(),
                    self.dataConfig.aircraftProduction
                );
                if (Array.isArray(aircraftProductionNode)) {
                    self.production(
                        aircraftProductionNode.map((x) => {
                            const aircraftForm = self.getNodeValue(x, "phase classification", "aircraft form");
                            const aircraftFunction = self.getNodeValue(x, "phase classification", "aircraft function");
                            const aircraftType = self.getNodeValue(x, "phase classification", "aircraft type");
                            const constructionMaterial = self.getNodeValue(x, "main construction material");
                            const constructionMethod = self.getNodeValue(x, "construction method");
                            const constructionTechnique = self.getNodeValue(x, "construction technique");
                            const dateQualifier = self.getNodeValue(x, "construction phase timespan", "date qualifier");
                            const displayDate = self.getNodeValue(x, "construction phase timespan", "display date");
                            const endDate = self.getNodeValue(x, "construction phase timespan", "end date");
                            const interpretationConfidence = self.getNodeValue(x, "phase classification", "phase certainty");
                            const method = self.getNodeValue(x, "construction method");
                            const period = self.getNodeValue(x, "period");
                            const phase = self.getNodeValue(x, "construction phase type");
                            const phaseDescription = self.getNodeValue(x, "phase classification", "phase classification description", "phase description");
                            const phaseCertainty = self.getNodeValue(x, "phase classification", "phase certainty");
                            const phaseEvidence = self.getNodeValue(x, "phase classification", "phase evidence type");
                            const placeOfManufacture = self.getNodeValue(x, "factory", "place of manufacture");
                            const startDate = self.getNodeValue(x, "construction phase timespan", "start date");
                            const tileid = self.getTileId(x);
                            return { aircraftForm, aircraftFunction, aircraftType, constructionMaterial, constructionMethod, constructionTechnique, dateQualifier, displayDate, endDate, interpretationConfidence, method, period, phase, phaseDescription, phaseCertainty, phaseEvidence, placeOfManufacture, startDate, tileid };
                        })
                    );
                }

                const maritimeProductionNode = self.getRawNodeValue(
                    params.data(),
                    self.dataConfig.maritimeProduction
                );
                if (Array.isArray(maritimeProductionNode)) {
                    self.production(
                        maritimeProductionNode.map((x) => {
                            const coveringMaterial = self.getNodeValue(x, "covering material");
                            const constructionMaterial = self.getNodeValue(x, "main construction material");
                            const constructionMethod = self.getNodeValue(x, "construction method");
                            const constructionTechnique = self.getNodeValue(x, "construction technique");
                            const dateQualifier = self.getNodeValue(x, "construction phase timespan", "construction phase date qualifier");
                            const displayDate = self.getNodeValue(x, "construction phase timespan", "construction phase display date");
                            const endDate = self.getNodeValue(x, "construction phase timespan", "construction phase end date");
                            const interpretationConfidence = self.getNodeValue(x, "phase classification", "phase certainty");
                            const method = self.getNodeValue(x, "construction method");
                            const period = self.getNodeValue(x, "cultural period");
                            const phase = self.getNodeValue(x, "construction phase type");
                            const phaseDescription = self.getNodeValue(x, "phase classification", "phase classification description", "phase description");
                            const phaseCertainty = self.getNodeValue(x, "phase classification", "phase certainty");
                            const phaseEvidence = self.getNodeValue(x, "phase classification", "construction phase evidence type");
                            const builder = self.getNodeValue(x, "builder");
                            const startDate = self.getNodeValue(x, "construction phase timespan", "construction phase start date");
                            const riggingType = self.getNodeValue(x, "phase classification", "type of rigging");
                            const propulsionType = self.getNodeValue(x, "phase classification", "propulsion type");
                            const ordnanceType = self.getNodeValue(x, "phase classification", "ordnance type");
                            const vesselType = self.getNodeValue(x, "phase classification", "maritime vessel type");
                            const fixtureType = self.getNodeValue(x, "phase classification", "fixtures and fittings type");
                            const tileid = self.getTileId(x);
                            return { builder, constructionMaterial, constructionMethod, constructionTechnique, coveringMaterial, dateQualifier, displayDate, endDate, fixtureType, interpretationConfidence, method, ordnanceType, period, phase, phaseDescription, phaseCertainty, phaseEvidence, propulsionType, riggingType, startDate, tileid, vesselType };
                        })
                    );
                }

                const dimensionsNode = self.getRawNodeValue(params.data(), self.dataConfig.dimensions);
                if (Array.isArray(dimensionsNode)) {
                    self.dimensions(
                        dimensionsNode.map((x) => {
                            const measurementUnit = self.getNodeValue(x, "dimension", "dimension measurement unit");
                            const type = self.getNodeValue(x, "dimension", "dimension type");
                            const qualifier = self.getNodeValue(x, "dimension", "dimension type qualifier");
                            const value = self.getNodeValue(x, "dimension", "dimension value");
                            const tileid = self.getTileId(x);
                            return { measurementUnit, type, qualifier, value, tileid };
                        })
                    );
                }

                const inscriptionsNode = self.getRawNodeValue(params.data(), self.dataConfig.inscriptions);
                if (Array.isArray(inscriptionsNode)) {
                    self.inscriptions(
                        inscriptionsNode.map((x) => {
                            const content = self.getNodeValue(x, "inscription content");
                            const language = self.getNodeValue(x, "inscription language");
                            const noteText = self.getNodeValue(x, "inscription note", "inscription note text");
                            const noteType = self.getNodeValue(x, "inscription note", "inscription note type");
                            const noteLanguage = self.getNodeValue(x, "inscription note", "inscription note language");
                            const translationText = self.getNodeValue(x, "translation", "translation text");
                            const translationTextType = self.getNodeValue(x, "translation", "translation text type");
                            const translationLanguage = self.getNodeValue(x, "translation", "translation language");
                            const tileid = self.getTileId(x);
                            return { content, language, noteText, noteType, noteLanguage, translationText, translationTextType, translationLanguage, tileid };
                        })
                    );
                }

                const componentsNode = self.getRawNodeValue(params.data(), "components");
                if (Array.isArray(componentsNode)) {
                    self.components(
                        componentsNode.map((x) => {
                            const constructionPhase = self.getNodeValue(x, { testPaths: [["associated area phase"], ["associated asset construction phase"], ["associated monument construction phase"]] });
                            const component = self.getNodeValue(x, "component", "component type");
                            const material = self.getNodeValue(x, "component", "component material");
                            const technique = self.getNodeValue(x, "construction technique");
                            const evidence = self.getNodeValue(x, { testPaths: [["component attribute assignment", "evidence type"], ["component attribute assignment", "component evidence type"]] });
                            const tileid = self.getTileId(x);
                            return { constructionPhase, component, material, technique, evidence, tileid };
                        })
                    );
                }

                if (self.dataConfig.usePhase) {
                    const usePhaseNode = self.getRawNodeValue(params.data(), "use phase") || [];
                    self.usePhases(
                        usePhaseNode.map((x) => {
                            var type = self.getNodeValue(x, { testPaths: [["use phase classification", "functional type"], ["use phase classification", "functional  craft type"]] });
                            const period = self.getNodeValue(x, "use phase period");
                            const startDate = self.getNodeValue(x, "use phase timespan", "use phase start date");
                            const endDate = self.getNodeValue(x, "use phase timespan", "use phase end date");
                            const dateQualifier = self.getNodeValue(x, "use phase timespan", "use phase date qualifier");
                            const displayDate = self.getNodeValue(x, "use phase display date");
                            const useEvidence = self.getNodeValue(x, "use phase classification", "use phase evidence type");
                            const descriptionType = self.getNodeValue(x, "use phase classification", "use phase classification description", "use phase description type");
                            const description = self.getRawNodeValue(x, "use phase classification", "use phase classification description", "use phase description", "@display_value");
                            const tileid = self.getTileId(x);
                            return { type, period, startDate, endDate, dateQualifier, displayDate, useEvidence, descriptionType, description, tileid };
                        })
                    );

                    self.stateThemes(
                        usePhaseNode
                            .map((x) => {
                                const period = self.getNodeValue(x, "use phase period");
                                const startDate = self.getNodeValue(x, "use phase timespan", "use phase start date");
                                const endDate = self.getNodeValue(x, "use phase timespan", "use phase end date");
                                const displayDate = self.getNodeValue(x, "use phase display date");
                                const dateQualifier = self.getNodeValue(x, "use phase timespan", "use phase date qualifier");
                                const theme = self.getNodeValue(x, "use phase classification", "state theme");
                                const useEvidence = self.getNodeValue(x, "use phase classification", "use phase evidence type");
                                const description = self.getRawNodeValue(x, "use phase classification", "use phase classification description", "use phase description", "@display_value");
                                const tileid = self.getTileId(x);
                                return { period, startDate, endDate, displayDate, dateQualifier, theme, useEvidence, description, tileid };
                            })
                            .filter(({ period, startDate, endDate, displayDate, dateQualifier, theme, useEvidence, description }) =>
                                [period, startDate, endDate, displayDate, dateQualifier, theme, useEvidence, description].some(
                                    (value) => value && value !== "--"
                                )
                            )
                    );
                }

                const organizationFormationNode = self.getRawNodeValue(params.data(), self.dataConfig.organizationFormation);
                if (Array.isArray(organizationFormationNode)) {
                    self.organizationFormation(
                        organizationFormationNode.map((x) => {
                            const startDate = self.getNodeValue(x, "timespan", "start date");
                            const endDate = self.getNodeValue(x, "timespan", "end date");
                            const dateQualifier = self.getNodeValue(x, "timespan", "date qualifier");
                            const organizationType = self.getNodeValue(x, "organization type");
                            const tileid = self.getTileId(x);
                            return { startDate, endDate, tileid, organizationType, dateQualifier };
                        })
                    );
                }

                const datesNode = self.getRawNodeValue(params.data(), self.dataConfig.dates);
                if (datesNode) {
                    const startDate = self.getNodeValue(datesNode, "earliest possible start date");
                    const endDate = self.getNodeValue(datesNode, "latest possible end date");
                    const tileid = self.getTileId(datesNode);
                    self.dates([{ startDate, endDate, tileid }]);
                }
            }
           
        },
        template: ClassificationsTemplate,
    }
);
