// In-game tuning panel: one row per setting, built from a field table.
// Excerpt: it shows the logic and does not build on its own.

void SWeaponMotionPanel::Rebuild()
{
	Rows->ClearChildren();
	if (Group == TEXT("Animations"))
		Rows->AddSlot().AutoHeight().Padding(
			0,
			5)[SNew(STextBlock)
				   .Font(TextFont())
				   .ColorAndOpacity(Ink())
				   .AutoWrapText(true)
				   .Text(Text(
					   NewArms()
						   ? TEXT("This gun uses the new arms clips below. The gameplay reload montage still sets the "
								  "reload time and when ammo is added.")
						   : TEXT("This gun uses the old arms. Assign an Arms hold to switch it to the new arms.")))];
	if (Group == TEXT("Hands / Reload"))
		Rows->AddSlot().AutoHeight().Padding(
			0, 5)[SNew(STextBlock)
					  .Font(TextFont())
					  .ColorAndOpacity(Ink())
					  .AutoWrapText(true)
					  .Text(Text(NewArms() ? TEXT("Visual only: ammo timing comes from the gameplay reload.")
										   : TEXT("Nothing here applies to old-arms guns.")))];
	int Shown = 0;
	const bool OwnFirst = Group == TEXT("Animations") && NewArms();
	auto Add = [&](const WeaponMotion::FField &F) {
		Rows->AddSlot().AutoHeight().Padding(0, 6)[Row(F)];
		++Shown;
	};
	if (OwnFirst)
		for (const auto &F : WeaponMotion::Fields())
			if (F.Group == Group && F.Kind == WeaponMotion::EKind::Animation && F.Id.StartsWith(TEXT("G.")) &&
				Relevant(F))
				Add(F);
	for (const auto &F : WeaponMotion::Fields())
		if (F.Group == Group && Relevant(F) &&
			!(OwnFirst && F.Kind == WeaponMotion::EKind::Animation && F.Id.StartsWith(TEXT("G."))))
			Add(F);
	if (Shown == 0 && !(Group == TEXT("Hands / Reload") && !NewArms()))
		Rows->AddSlot().AutoHeight().Padding(0, 6)[SNew(STextBlock)
													   .Font(TextFont())
													   .ColorAndOpacity(MutedColor())
													   .Text(Text(TEXT("No settings here apply to this gun.")))];
}

TSharedRef<SWidget> SWeaponMotionPanel::Row(const WeaponMotion::FField &F)
{
	using namespace WeaponMotion;
	TSharedPtr<SVerticalBox> Box;
	const FSlateFontInfo NoteFont = TextFont(-4.f);
	const FString &Note = WeaponMotion::Note(F.Id);
	auto Result = SNew(SVerticalBox) +
				  SVerticalBox::Slot().AutoHeight()[SNew(STextBlock)
														.Text(Text(Label(F)))
														.Font(TextFont())
														.ColorAndOpacity(Ink())
														.ToolTipText(Text(F.Hint + TEXT("\n") + F.Id))] +
				  SVerticalBox::Slot().AutoHeight().Padding(0, 1, 0, 3)[SNew(STextBlock)
																			.Text(Text(Note.IsEmpty() ? F.Hint : Note))
																			.Font(NoteFont)
																			.ColorAndOpacity(NoteColor())
																			.AutoWrapText(true)];
	Box = Result;
	const bool Available = Session->Available(F);
	if (!Available)
	{
		Box->AddSlot().AutoHeight()[SNew(STextBlock)
										.Text(Text(TEXT("Unavailable in the current animation path")))
										.Font(TextFont())
										.ColorAndOpacity(MutedColor())];
		return Box.ToSharedRef();
	}
	if (F.Kind == EKind::Animation || F.Kind == EKind::Mesh)
	{
		const bool Hold = F.Id == TEXT("W.WS_HoldPose");
		Box->AddSlot().AutoHeight()[SNew(SObjectPropertyEntryBox)
										.AllowedClass(F.Kind == EKind::Mesh			? UStaticMesh::StaticClass()
													  : F.Id.StartsWith(TEXT("G.")) ? UAnimSequenceBase::StaticClass()
													  : Hold						? UAnimSequence::StaticClass()
																					: UAnimMontage::StaticClass())
										.ObjectPath_Lambda([this, F] {
											const FString S = Session->Get(F);
											return S == TEXT("None") ? FString() : S;
										})
										.AllowClear(F.Id != TEXT("W.WS_ReloadMontage"))
										.OnObjectChanged_Lambda([this, F](const FAssetData &Asset) {
											Session->Set(F,
														 Asset.IsValid() ? Asset.GetObjectPathString() : TEXT("None"));
											RebuildSoon();
										})];
	}
	else if (F.Kind == EKind::Name)
		Box->AddSlot().AutoHeight()[SNew(SEditableTextBox)
										.Style(&BoxStyle())
										.Font(Font)
										.Text_Lambda([this, F] { return Text(Session->Get(F)); })
										.OnTextCommitted_Lambda([this, F](const FText &Value, ETextCommit::Type) {
											const FString Old = Session->Get(F);
											Session->Set(F, Value.ToString());
											if (Session->Get(F) != Old)
												RebuildSoon();
										})];
	else if (F.Kind == EKind::Boolean)
		Box->AddSlot().AutoHeight()[SNew(SCheckBox)
										.ForegroundColor(Black)
										.IsChecked_Lambda([this, F] {
											return Session->Get(F).Equals(TEXT("True"), ESearchCase::IgnoreCase)
													   ? ECheckBoxState::Checked
													   : ECheckBoxState::Unchecked;
										})
										.OnCheckStateChanged_Lambda([this, F](ECheckBoxState S) {
											Session->Set(F,
														 S == ECheckBoxState::Checked ? TEXT("True") : TEXT("False"));
											RebuildSoon();
										})];
	else if (F.Kind == EKind::FireMode)
	{
		auto Modes = SNew(SHorizontalBox);
		const TCHAR *Names[] = {TEXT("Auto"), TEXT("Montage"), TEXT("Procedural")};
		for (int I = 0; I < 3; ++I)
			Modes->AddSlot().FillWidth(1)[SNew(SButton)
											  .ButtonStyle(&ButtonStyle())
											  .Text(Text(Names[I]))
											  .ForegroundColor(Black)
											  .ButtonColorAndOpacity_Lambda([this, F, I] {
												  return int(Session->Number(F)) == I ? Cyan : TabIdle;
											  })
											  .OnClicked_Lambda([this, F, I] {
												  Session->SetNumber(F, I);
												  return FReply::Handled();
											  })];
		Box->AddSlot().AutoHeight()[Modes];
	}
	else
	{
		auto Values = SNew(SHorizontalBox);
		const bool Triple = F.Kind == EKind::Vector || F.Kind == EKind::Rotation;
		for (int Axis = 0; Axis < (Triple ? 3 : 1); ++Axis)
		{
			auto AxisBox = SNew(SVerticalBox);
			if (Triple)
				AxisBox->AddSlot().AutoHeight()[SNew(STextBlock)
													.Font(TextFont())
													.ColorAndOpacity(Ink())
													.Text(Text(F.Kind == EKind::Rotation ? (Axis == 0	? TEXT("Pitch")
																							: Axis == 1 ? TEXT("Yaw")
																										: TEXT("Roll"))
																						 : (Axis == 0	? TEXT("X")
																							: Axis == 1 ? TEXT("Y")
																										: TEXT("Z"))))];
			AxisBox->AddSlot()
				.AutoHeight()[SNew(SNumericEntryBox<double>)
								  .EditableTextBoxStyle(&BoxStyle())
								  .SpinBoxStyle(&SpinStyle())
								  .Font(Font)
								  .MinValue(F.Min)
								  .MaxValue(F.Max)
								  .MinSliderValue(F.Min)
								  .MaxSliderValue(F.Max)
								  .Delta(F.Step)
								  .AllowSpin(true)
								  .Value_Lambda([this, F, Axis] { return TOptional<double>(Session->Number(F, Axis)); })
								  .OnValueChanged_Lambda([this, F, Axis](double V) { Session->SetNumber(F, V, Axis); })
								  .OnValueCommitted_Lambda([this, F, Axis](double V, ETextCommit::Type) {
									  Session->SetNumber(F, V, Axis);
								  })];
			Values->AddSlot().FillWidth(1).Padding(2, 0)[AxisBox];
		}
		Box->AddSlot().AutoHeight()[Values];
	}
	return Box.ToSharedRef();
}
